"""Правила студии. Время в расписании — минуты с полуночи в зоне салона."""
from datetime import datetime, timedelta
from pathlib import Path
import json
import re
import uuid

CATALOG = json.loads(Path(__file__).with_name("catalog.json").read_text("utf8"))
GROUPS = [name for name, _ in CATALOG]
HORIZON = 45


def initial():
    services = []
    for group, (_, items) in enumerate(CATALOG):
        for name, price, minutes, photo in items:
            services.append(dict(id=str(len(services)+1), group=group, name=name,
                                 price=price, minutes=minutes, photo=photo, active=True))
    return dict(services=services, visits=[], staff=[], opening=600, closing=1200, days=list(range(7)))


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def require(ok, message="Проверьте заполненные поля", status=400):
    if not ok:
        raise Problem(message, status)


def number(n, low, high, step=1):
    require(type(n) is int and low <= n <= high and n % step == 0)
    return n


def clean(text, limit):
    require(isinstance(text, str) and 1 <= len(text.strip()) <= limit)
    return " ".join(text.split())


def contact_phone(value):
    error = "Введите российский номер: +7 (999) 123-45-67."
    require(isinstance(value, str) and len(value) <= 32, error)
    phone = re.sub(r"[\s().-]", "", value)
    require(re.fullmatch(r"(?:\+?7|8)?[3489][0-9]{9}", phone), error)
    return "+7" + phone[-10:]


def find(items, key):
    value = next((x for x in items if x["id"] == key), None)
    require(value, "Данные изменились. Обновите список.", 409)
    return value


def moment(day, minute):
    return datetime.fromisoformat(day) + timedelta(minutes=minute)


def clock(m):
    return f"{m//60:02}:{m%60:02}"


def describe(visit):
    d = moment(visit["day"], visit["start"])
    return f'{d:%d.%m.%Y в %H:%M} · {visit["name"]}'


class Salon:
    def __init__(self, state, now, actor, owners, zone, address, allow_staff=True):
        self.s = state
        self.now = now
        self.today = now.date()
        self.uid, self.name = actor
        self.owners = owners
        self.owner = self.uid in owners
        self.admin = self.owner or (allow_staff and self.uid in state["staff"])
        self.zone, self.address = zone, address
        self.visits = state["visits"]
        self.services = state["services"]

    def date(self, day):
        require(isinstance(day, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", day))
        try:
            d = datetime.fromisoformat(day).date()
        except ValueError:
            raise Problem("Неверная дата")
        require(0 <= (d-self.today).days < HORIZON, "Эта дата вне расписания", 409)
        return d

    def available(self, day, start, end, exclude=None):
        return not any(x["day"] == day and x["id"] != exclude and start < x["end"]
                       and x["start"] < end for x in self.visits)

    def visit(self, key):
        v = find(self.visits, key)
        require(self.admin or v["uid"] == self.uid, "Нет доступа", 403)
        return v

    def slots(self, duration, exclude=None):
        result = {}
        for offset in range(HORIZON):
            d = self.today + timedelta(days=offset)
            day = d.isoformat()
            result[day] = []
            if d.weekday() not in self.s["days"]:
                continue
            for t in range(self.s["opening"], self.s["closing"]-duration+1, 30):
                if offset == 0 and moment(day, t) <= self.now:
                    continue
                result[day].append([t, self.available(day, t, t+duration, exclude)])
        return result

    def manage(self, action, p):
        require(self.admin, "Только для администратора", 403)
        if action == "access":
            require(self.owner, "Только для владельца", 403)
            uid = clean(p.get("uid"), 19)
            require(re.fullmatch(r"[1-9][0-9]{0,18}", uid) and uid not in self.owners, "Проверьте ID MAX")
            staff = self.s["staff"]
            if p.get("grant") is True and uid not in staff:
                staff.append(uid)
            elif p.get("grant") is False and uid in staff:
                staff.remove(uid)
        elif action == "hours":
            a = number(p.get("opening"), 0, 1410, 30)
            b = number(p.get("closing"), 30, 1440, 30)
            days = p.get("days")
            require(a < b and isinstance(days, list) and 1 <= len(days) <= 7, "Проверьте график")
            self.s.update(opening=a, closing=b, days=sorted({number(i, 0, 6) for i in days}))
        elif action == "service":
            i = number(p.get("group"), 0, len(GROUPS)-1)
            fields = dict(group=i, name=clean(p.get("name"), 100),
                          price=number(p.get("price"), 0, 999999))
            if "minutes" in p:
                fields["minutes"] = number(p["minutes"], 15, 720, 15)
            if p.get("id"):
                find(self.services, p["id"]).update(fields)
            else:
                fields.setdefault("minutes", 60)
                self.services.append(dict(id=uuid.uuid4().hex, active=True,
                                          photo=CATALOG[i][1][0][3], **fields))
        elif action == "activate":
            require(type(p.get("active")) is bool)
            find(self.services, p.get("id"))["active"] = p["active"]
        elif action == "block":
            day = p.get("day")
            self.date(day)
            a = number(p.get("start"), 0, 1439, 15)
            b = number(p.get("end"), 15, 1440, 15)
            require(a < b and moment(day, b) > self.now, "Проверьте интервал")
            require(self.available(day, a, b), "В этом интервале уже есть запись", 409)
            self.visits.append(dict(id=uuid.uuid4().hex, day=day, start=a, end=b, uid=None,
                                    client="", name="Время закрыто", block=True))
        else:
            raise Problem("Неизвестное действие")

    def handle(self, p):
        action = p.get("action")
        if action == "state":
            return self.view()
        if action == "cancel":
            v = self.visit(p.get("id"))
            require(v["block"] or moment(v["day"], v["start"]) > self.now, "Визит уже начался")
            self.visits.remove(v)
            return self.view()
        if action not in ("slots", "book", "move"):
            self.manage(action, p)
            return self.view()
        old = None
        if action == "move" or (action == "slots" and p.get("move")):
            old = self.visit(p.get("move"))
            require(not old["block"] and moment(old["day"], old["start"]) > self.now,
                    "Перенос уже недоступен", 409)
            service = old
        else:
            service = find(self.services, p.get("service"))
            require(service["active"], "Услуга скрыта. Выберите другую.", 409)
        calendar = self.slots(service["minutes"], old and old["id"])
        if action == "slots":
            return dict(calendar=calendar, name=service["name"], price=service["price"])
        day = p.get("day")
        self.date(day)
        start = number(p.get("start"), 0, 1439, 30)
        require([start, True] in calendar[day], "Это время уже недоступно. Выберите другое.", 409)
        require(all(p.get(k) == service[k] for k in ("name", "price"))
                and p.get("minutes",service["minutes"]) == service["minutes"],
                "Условия изменились. Проверьте стоимость и время.", 409)
        if old:
            require(old["day"] == p.get("fromDay") and old["start"] == p.get("fromStart"),
                    "Запись уже перенесли", 409)
            v = old
        else:
            manual = p.get("manual") is True
            require(not manual or self.admin, "Только для администратора", 403)
            v = dict(id=uuid.uuid4().hex, uid=None if manual else self.uid, block=False,
                     client=clean(p.get("client"), 80) if manual else self.name,
                     service=service["id"], **{k: service[k] for k in ("name","price","minutes","photo")})
            if not manual or p.get("phone"):
                require(not manual or self.owner, "Телефон доступен только владельцу.", 403)
                v["phone"] = contact_phone(p.get("phone"))
            self.visits.append(v)
        v.update(day=day, start=start, end=start+service["minutes"], reminded=self.today.isoformat())
        v.pop("lease", None)
        return dict(self.view(), saved=v["id"])

    def view(self):
        visits = sorted((x for x in self.visits if (self.admin or x["uid"] == self.uid)
                         and moment(x["day"], x["end"]) > self.now),
                        key=lambda x: (x["day"], x["start"]))
        visible = []
        for visit in visits:
            row = visit.copy()
            if not row["block"]:
                row.pop("end", None)
                row.pop("minutes", None)
            if not self.owner and self.uid != row["uid"]:
                row.pop("phone", None)
            visible.append(row)
        services = [{k:v for k,v in x.items() if k != "minutes"}
                    for x in self.services if self.admin or x["active"]]
        return dict(uid=self.uid, name=self.name, owner=self.owner, admin=self.admin,
                    staff=self.s["staff"] if self.owner else [], visits=visible, groups=GROUPS,
                    services=services,
                    today=self.today.isoformat(), last=(self.today+timedelta(days=HORIZON-1)).isoformat(),
                    opening=self.s["opening"], closing=self.s["closing"], days=self.s["days"],
                    zone=self.zone, address=self.address)
