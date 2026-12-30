import hmac
from html import escape
from threading import Event
import json
import mimetypes
from pathlib import Path
import re
import ssl
import time
import mailing
from datetime import datetime, timedelta
from urllib.parse import parse_qsl
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from salon import Salon, Problem, require, moment, describe, initial, clean, find, clock

PUBLIC = Path(__file__).with_name("public")
ASSETS = {"/"+p.name: p for p in PUBLIC.iterdir() if p.is_file()}
ASSETS["/"] = PUBLIC/"index.html"
MAX_API = "https://platform-api2.max.ru"
DEMO = {"client": ("101", "Анна"), "other": ("102", "Ирина"), "admin": ("100", "Администратор")}
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()
WEEKDAYS = "понедельник вторник среда четверг пятница суббота воскресенье".split()


def visit_message(v, event, address="", zone="Europe/Moscow"):
    start = moment(v["day"], v["start"])
    date = f"{start.day} {MONTHS[start.month-1]}, {WEEKDAYS[start.weekday()]}"
    when = f"{date} · {clock(v['start'])}"
    time_zone = "московское время" if zone == "Europe/Moscow" else "время студии"
    if event == "cancel":
        return (f"Запись в BLOOM отменена\n\n{v['name']}\n{when} ({time_zone})"
                "\n\nЕсли захотите прийти в другой день, выберите новое время ниже."), None
    title, image = {
        "book": ("Ваша запись подтверждена 🌸\nЖдём вас в студии BLOOM!", "bloom-confirm.jpg"),
        "move": ("Запись перенесена 🌿\nЖдём вас в BLOOM в новое время.", "bloom-confirm.jpg"),
        "two": ("Послезавтра встречаемся в BLOOM 🌿", None),
        "tomorrow": ("Завтра ждём вас в BLOOM 🌸", "bloom-tomorrow.jpg"),
        "today": (f"Сегодня в {clock(v['start'])} ждём вас в BLOOM 🌷", "bloom-today.jpg"),
    }[event]
    price = f"{v['price']:,}".replace(",", " ")+" ₽"
    lines = [title, "", f"📅 {when} ({time_zone})", f"{v['name']} · {price}"]
    if address:
        lines.append("📍 "+address)
    lines.extend(["", "Если планы изменились, перенесите или отмените визит в «Моих записях»."])
    return "\n".join(lines), image


def authenticate(raw, token):
    try:
        pairs = parse_qsl(raw, strict_parsing=True, keep_blank_values=True, max_num_fields=40)
        values = dict(pairs)
        if not token or len(values) != len(pairs) or any("\n" in k+v for k,v in pairs):
            raise ValueError()
        signature = values.pop("hash")
        text = "\n".join(f"{key}={values[key]}" for key in sorted(values))
        key = hmac.digest(b"WebAppData", token.encode(), "sha256")
        expected = hmac.digest(key, text.encode(), "sha256").hex()
        if not hmac.compare_digest(signature, expected):
            raise ValueError()
        issued = int(values["auth_date"])
        if issued > 10**12:
            issued //= 1000
        if not -60 <= time.time()-issued <= 3600:
            raise ValueError()
        user = json.loads(values["user"])
        if not isinstance(user, dict) or type(user.get("id")) is not int or user["id"] <= 0:
            raise ValueError()
        name = " ".join(str(user.get(k) or "").strip() for k in ("first_name", "last_name")).strip()
        return str(user["id"]), name[:80] or "Гость"
    except (ValueError, KeyError, TypeError):
        raise Problem("Откройте мини-приложение заново через бота BLOOM в MAX.", 401)


def max_request(token, path, body):
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=str(Path(__file__).with_name("max-root.pem")))
    req = Request(MAX_API+path, json.dumps(body).encode(),
                  {"Authorization":token, "Content-Type":"application/json"})
    with urlopen(req, timeout=7, context=context) as reply:
        return json.load(reply)


class App:
    def __init__(self, store, config, demo=False):
        self.db = store
        self.new_booking = Event()
        self.mail_changed = Event()
        self.demo = demo
        self.token = "" if demo else config.get("BOT_TOKEN", "")
        self.secret = config.get("WEBHOOK_SECRET", "")
        raw_ids = "100" if demo else config.get("OWNER_ID", "")
        self.owners = frozenset(uid.strip() for uid in raw_ids.split(",")
                                if re.fullmatch(r"[1-9][0-9]{0,18}", uid.strip()))
        self.owner_only = not demo and config.get("BOOKING_MODE") != "public"
        self.allow_staff = demo or (not self.owner_only and config.get("ADMIN_MODE") != "owners")
        self.base = config.get("PUBLIC_URL","").rstrip("/")
        self.bot = config.get("BOT_USERNAME","").lstrip("@")
        self.address = config.get("ADDRESS","")
        self.scheduler_key = config.get("NOCONFIG_SCHEDULER_KEY", "")
        self.tz = ZoneInfo(config.get("SALON_TZ", "Europe/Moscow"))
        self.ready = bool(self.token and self.bot and self.base.startswith("https://")
                          and re.fullmatch(r"[a-zA-Z0-9-]{24,128}", self.secret))

    def now(self):
        return datetime.now(self.tz).replace(tzinfo=None)

    def send(self, uid, text, welcome=False, *, image=None, visit_id=None, rebook=False):
        attachments = []
        if welcome:
            image = "bloom.jpg"
        if image:
            attachments.append({"type":"image","payload":{"url":self.base+"/"+image}})
        button = dict(type="open_app", text="Записаться" if welcome or rebook else "Мои записи",
                      web_app=self.bot, payload="new" if welcome or rebook else "mine")
        rows = [[button]]
        if visit_id:
            rows[0].append(dict(type="open_app", text="Перенести", web_app=self.bot, payload="move_"+visit_id))
        if welcome and str(uid) in self.owners:
            rows.append([dict(type="open_app", text="Админ-панель", web_app=self.bot, payload="admin")])
            if not self.owner_only:
                rows.append([dict(type="open_app", text="Рассылки", web_app=self.bot, payload="mail")])
        if welcome and not self.owner_only:
            rows.append([dict(type="open_app", text="Новости и акции", web_app=self.bot, payload="news")])
        attachments.append({"type":"inline_keyboard","payload":{"buttons":rows}})
        path = "/messages?user_id="+str(int(uid))
        try:
            return max_request(self.token, path, dict(text=text, attachments=attachments, notify=True))
        except HTTPError as error:
            if not image or error.code not in (400, 422):
                raise
            # MAX отклонил сообщение с фото. Текст и кнопки важнее иллюстрации.
            return max_request(self.token, path, dict(text=text, attachments=attachments[1:], notify=True))

    def send_visit(self, v, event):
        text, image = visit_message(v, event, self.address, self.tz.key)
        return self.send(v["uid"], text, image=image, rebook=event=="cancel",
                         visit_id=v["id"] if event!="cancel" else None)

    def webhook(self, secret, data):
        require(self.ready and hmac.compare_digest(self.secret.encode(), secret.encode()), "Нет доступа", 403)
        cmd = ""
        if data.get("update_type") == "bot_started":
            user = data["user"]
        elif data.get("update_type") == "message_created":
            msg = data["message"]
            if msg.get("recipient",{}).get("chat_type") != "dialog":
                return {}
            user = msg["sender"]
            cmd = (msg["body"].get("text") or "").strip().lower()
            if cmd not in ("/start","записаться","начать","/id","/stop","отписаться"):
                return {}
        else:
            return {}
        uid = str(int(user["user_id"]))
        if cmd in ("/stop","отписаться"):
            mailing.subscribe(self.db,uid,False,self.now())
            max_request(self.token, "/messages?user_id="+uid,
                        {"text":"Вы отписались от новостей BLOOM. Напоминания о визитах останутся."})
            return {}
        if cmd == "/id" or (self.owner_only and not self.owners):
            max_request(self.token, "/messages?user_id="+uid, {"text": "Ваш ID в MAX: "+uid})
            return {}
        if self.owner_only and uid not in self.owners:
            max_request(self.token, "/messages?user_id="+uid, {"text": "BLOOM пока работает в тестовом режиме. Запись ещё не открыта."})
            return {}
        self.send(user["user_id"], "Здравствуйте! Вас приветствует администратор студии красоты BLOOM 🌸\n\n"
                  "Здесь можно записаться на маникюр, педикюр, оформление бровей и ресниц. "
                  "Нажмите «Записаться», выберите услугу и удобное время. Я напомню о визите в этом чате."
                  + ("\n\n"+self.address if self.address else ""), True)
        return {}

    def client_card(self, recipient, visit, new=False):
        name = escape(visit["client"])
        mention = f'<a href="max://user/{int(visit["uid"])}">{name}</a>'
        title = "Новая запись в BLOOM" if new else "Контакт клиента BLOOM"
        phone = "\nТелефон: " + escape(visit["phone"]) if visit.get("phone") else ""
        text = (f"<b>{title}</b>\n{mention}{phone}\n{escape(describe(visit))}\n{visit['price']} ₽"
                "\n\nНажмите на имя, чтобы открыть профиль в MAX.")
        button = dict(type="open_app", text="Заявки", web_app=self.bot, payload="admin")
        return max_request(self.token, "/messages?user_id="+recipient,
                           dict(text=text, format="html", notify=True,
                                attachments=[dict(type="inline_keyboard",payload=dict(buttons=[[button]]))]))

    def flush_clients(self):
        if not self.ready:
            return
        def claim(state):
            now = self.now()
            visits = {v["id"]:v for v in state["visits"]}
            jobs = state.get("client_alerts", [])
            for job in list(jobs):
                v = job.get("cancelled") or visits.get(job["visit"])
                if (not v or job["tries"] >= 6 or job["expires"] <= time.time()
                        or (job["event"] != "cancel" and moment(v["day"],v["start"]) <= now)
                        or (self.owner_only and v["uid"] not in self.owners)):
                    jobs.remove(job)
                    continue
                if job["after"] <= time.time():
                    job["after"] = time.time() + min(60 * 2**job["tries"], 900)
                    job["tries"] += 1
                    return job.copy(), v.copy()

        for _ in range(32):
            pending = self.db.transact(claim)
            if not pending:
                break
            job, v = pending
            try:
                self.send_visit(v, job["event"])
            except Exception as exc:
                print("MAX: ошибка подтверждения", type(exc).__name__, flush=True)
                continue
            def finish(state):
                jobs = state["client_alerts"]
                if job in jobs:
                    jobs.remove(job)
                    if job["event"] != "cancel":
                        find(state["visits"],job["visit"])["reminded"] = self.now().date().isoformat()
            self.db.transact(finish)

    def flush_alerts(self):
        if not self.ready:
            return
        def claim(state):
            visits = {v["id"]:v for v in state["visits"]}
            jobs = state.get("booking_alerts", [])
            jobs[:] = [j for j in jobs if j["owner"] in self.owners and j["visit"] in visits
                       and moment(visits[j["visit"]]["day"],visits[j["visit"]]["end"]) > self.now()]
            for job in jobs:
                if job["after"] <= time.time() and job["tries"] < 6:
                    job["tries"] += 1
                    job["after"] = time.time() + min(60 * 2**(job["tries"]-1), 900)
                    return job.copy(), visits[job["visit"]].copy()

        for _ in range(32):
            pending = self.db.transact(claim)
            if not pending:
                break
            job, visit = pending
            try:
                self.client_card(job["owner"], visit, new=True)
            except Exception as exc:
                print("MAX: ошибка отправки заявки",type(exc).__name__,flush=True)
                continue
            def finish(state):
                jobs = state["booking_alerts"]
                if job in jobs:
                    jobs.remove(job)
            self.db.transact(finish)

    def tick(self):
        now = self.now()
        today = now.date().isoformat()
        # Не держим транзакцию базы во время сетевого запроса.
        def claim(state):
            visits = state["visits"]
            visits[:] = [v for v in visits if moment(v["day"],v["end"]) > now-timedelta(days=1)]
            waiting = {j["visit"] for j in state.get("client_alerts",[]) if j["expires"] > time.time()}
            for v in visits:
                if not v["uid"] or v["id"] in waiting or (self.owner_only and v["uid"] not in self.owners):
                    continue
                start = moment(v["day"],v["start"])
                days = (start.date() - now.date()).days
                if (days in (0,1,2) and v["reminded"] != today and 8 <= now.hour < 21
                        and start > now and v.get("lease",0) < time.time()):
                    v["lease"] = time.time()+300
                    return v.copy(), ("today","tomorrow","two")[days]
        for _ in range(50):
            pending = self.db.transact(claim)
            if not pending:
                break
            item, event = pending
            def record(state):
                for v in state["visits"]:
                    if v["id"] == item["id"] and v.get("lease") == item["lease"]:
                        v["reminded"] = today
                        del v["lease"]
            try:
                self.send_visit(item, event)
            except Exception:
                print("MAX: напоминание не доставлено, повтор через 5 минут", flush=True)
                continue
            self.db.transact(record)

    def dispatch(self, env):
        path = env["PATH_INFO"]
        if path == "/reminders":
            supplied = env.get("HTTP_X_NOCONFIG_SCHEDULER_KEY", "")
            require(self.ready and self.scheduler_key and
                    hmac.compare_digest(self.scheduler_key.encode(), supplied.encode()), "Нет доступа", 403)
            self.flush_clients()
            self.flush_alerts()
            self.tick()
            return dict(ok=True)
        if env["REQUEST_METHOD"] == "GET":
            if path == "/health":
                return dict(ok=True)
            photo = re.fullmatch(r"/news/([a-f0-9]{48})\.jpg",path)
            if photo:
                return mailing.image(self.db,photo[1])
            require(path in ASSETS, "Нет такой страницы", 404)
            file = ASSETS[path]
            body = file.read_bytes()
            if self.demo and file.suffix == ".html":
                body = body.replace(b'<script src="https://st.max.ru/js/max-web-app.js"></script>', b'')
            kind = {".js":"application/javascript",".woff2":"font/woff2",".webp":"image/webp"}.get(
                file.suffix, mimetypes.guess_type(file.name)[0] or "application/octet-stream")
            return kind, body
        require(env["REQUEST_METHOD"] == "POST" and path in ("/api","/max"), "Нет такой страницы", 404)
        require(env.get("CONTENT_TYPE","").split(";")[0] == "application/json")
        size = int(env.get("CONTENT_LENGTH") or "0")
        require(0 < size <= (1048576 if path == "/max" else 750000))
        try:
            p = json.loads(env["wsgi.input"].read(size))
        except (ValueError, RecursionError):
            raise Problem("Некорректный запрос")
        require(isinstance(p, dict))
        require(size<=32768 or path=="/max" or p.get("action")=="mailCreate")
        if path == "/max":
            return self.webhook(env.get("HTTP_X_MAX_BOT_API_SECRET",""), p)
        if self.demo:
            actor = DEMO.get(str(p.get("role")), DEMO["client"])
        else:
            raw = p.get("initData") if isinstance(p.get("initData"), str) else ""
            if (not raw and self.ready and not self.owner_only and p.get("role") == "client"
                    and p.get("action") in ("state", "slots") and not p.get("move")):
                def browse(state):
                    return Salon(state, self.now(), ("0", "Просмотр"), frozenset(),
                                 self.tz.key, self.address, allow_staff=False).handle(p)
                return dict(self.db.transact(browse), preview=True, openBot=self.bot)
            actor = authenticate(raw, self.token) if self.ready and (raw or not self.owner_only) else None
            if actor is None or (self.owner_only and actor[0] not in self.owners):
                require(p.get("action") in ("state", "slots"), "Запись пока закрыта.", 403 if self.ready else 503)
                preview = Salon(initial(), self.now(), ("0", "Просмотр"), frozenset(), self.tz.key, self.address)
                return dict(preview.handle(p), preview=True)
            if self.owner_only or not self.allow_staff:
                require(p.get("action") != "access", "Админ-панель доступна только владельцам.", 403)
        action = p.get("action")
        if action in ("news","mailList","mailCreate","mailCancel"):
            require(self.demo or not self.owner_only, "Рассылки выключены в закрытом режиме",403)
            if action=="news":
                return mailing.subscribe(self.db,actor[0],p.get("enabled"),self.now())
            require(actor[0] in self.owners, "Только для владельца",403)
            result=mailing.manage(self.db,actor[0],p,self.now())
            if action=="mailCreate":
                self.mail_changed.set()
            return result
        if action in ("contact","write"):
            require(actor[0] in self.owners, "Только для владельца", 403)
            visit = self.db.transact(lambda state: find(state["visits"],p.get("id")).copy())
            require(visit.get("uid") and not visit["block"] and moment(visit["day"],visit["end"]) > self.now(),
                    "Контакт доступен только для действующей записи из MAX.")
            if self.demo:
                return dict(demo=True)
            message = clean(p.get("message"), 1000) if action=="write" else None
            try:
                if action=="contact":
                    self.client_card(actor[0], visit)
                else:
                    max_request(self.token, "/messages?user_id="+str(int(visit["uid"])),
                                dict(text="Администратор BLOOM · "+describe(visit)+"\n\n"+message, notify=True))
            except Exception:
                raise Problem("MAX не подтвердил отправку. Проверьте чат перед повтором.",502)
            return dict(ok=True)
        online_booking = self.ready and action=="book" and p.get("manual") is not True
        def transact(state):
            salon = Salon(state, self.now(), actor, self.owners, self.tz.key, self.address, self.allow_staff)
            cancelled = salon.visit(p.get("id")) if action == "cancel" else None
            result = salon.handle(p)
            if self.ready and action in ("book","move","cancel"):
                visit = cancelled or find(state["visits"],result["saved"])
                if visit["uid"]:
                    jobs = state.setdefault("client_alerts",[])
                    jobs[:] = [j for j in jobs if j["visit"]!=visit["id"]]
                    job = dict(visit=visit["id"],event=action,tries=0,after=0,expires=time.time()+86400)
                    if cancelled:
                        job["cancelled"] = {k:visit[k] for k in ("uid","day","start","end","name")}
                    jobs.append(job)
            if online_booking:
                state.setdefault("booking_alerts",[]).extend(
                    dict(visit=result["saved"], owner=owner, tries=0, after=0) for owner in sorted(self.owners))
            return result
        result = self.db.transact(transact)
        if self.ready and action in ("book","move","cancel"):
            self.new_booking.set()
        if self.demo or not self.owner_only:
            result["subscribed"]=mailing.subscribed(self.db,actor[0])
        return dict(result, demo=self.demo, allowStaff=self.allow_staff)

    def __call__(self, env, start_response):
        from http import HTTPStatus
        status = 200
        try:
            result = self.dispatch(env)
        except Problem as e:
            result, status = {"error":str(e)}, e.status
        except Exception as e:
            print("Ошибка обработки:", type(e).__name__, flush=True)
            result, status = {"error":"Нет ответа от сервера. Проверьте записи и повторите попытку."}, 500
        kind, data = result if isinstance(result,tuple) else (
            "application/json", json.dumps(result,ensure_ascii=False).encode())
        headers = [("Content-Type",kind), ("Content-Length",str(len(data))),
                   ("X-Content-Type-Options","nosniff"), ("Referrer-Policy","no-referrer"),
                   ("Cache-Control","no-store" if kind in ("application/json","text/html") else "public, max-age=3600"),
                   ("Content-Security-Policy","default-src 'self'; script-src 'self' https://st.max.ru; "
                    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; object-src 'none'; "
                    "frame-ancestors 'self' https://web.max.ru https://max.ru https://noconfig.app https://noconfig.lol")]
        start_response(f"{status} {HTTPStatus(status).phrase}",headers)
        return [data]
