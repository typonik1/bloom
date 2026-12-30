"""Добровольные подписки. Очередь и фото не занимают место в документе записей."""
import base64
import re
import secrets
from datetime import datetime, timedelta
from urllib.error import HTTPError

from salon import Problem, require


def setup(sql):
    sql("CREATE TABLE IF NOT EXISTS bloom_news(uid TEXT PRIMARY KEY, joined TEXT NOT NULL)")
    sql("""CREATE TABLE IF NOT EXISTS bloom_campaigns(
            id TEXT PRIMARY KEY, author TEXT NOT NULL, body TEXT NOT NULL, due TEXT NOT NULL,
            media TEXT UNIQUE, photo BYTEA, stopped INTEGER NOT NULL DEFAULT 0)""")
    sql("""CREATE TABLE IF NOT EXISTS bloom_deliveries(
            campaign TEXT REFERENCES bloom_campaigns(id) ON DELETE CASCADE,
            uid TEXT, status TEXT NOT NULL, changed TEXT NOT NULL,
            PRIMARY KEY(campaign,uid))""")
    sql("CREATE INDEX IF NOT EXISTS bloom_queue ON bloom_deliveries(status,campaign)")


def stamp(now):
    return now.isoformat(timespec="seconds")


def subscribe(db, uid, enabled, now):
    require(type(enabled) is bool)
    with db.mail() as sql:
        if enabled:
            sql("INSERT INTO bloom_news VALUES(?,?) ON CONFLICT(uid) DO NOTHING", (uid,stamp(now)))
        else:
            sql("DELETE FROM bloom_news WHERE uid=?", (uid,))
            sql("UPDATE bloom_deliveries SET status='skipped' WHERE uid=? AND status='waiting'", (uid,))
    return dict(subscribed=enabled)


def subscribed(db, uid):
    with db.mail() as sql:
        return bool(sql("SELECT 1 FROM bloom_news WHERE uid=?", (uid,)).fetchone())


def image(db, key):
    with db.mail() as sql:
        row=sql("SELECT photo FROM bloom_campaigns WHERE media=?", (key,)).fetchone()
        require(row and row[0], "Картинка недоступна", 404)
        return "image/jpeg", bytes(row[0])


def decode_photo(value):
    if not value:
        return None
    require(isinstance(value,str) and value.startswith("data:image/jpeg;base64,"))
    try:
        data=base64.b64decode(value.split(",",1)[1], validate=True)
    except ValueError:
        raise Problem("Не удалось прочитать картинку")
    require(64<len(data)<=510000 and data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"),
            "Выберите другую картинку. Нужен JPEG до 510 КБ после сжатия.")
    return data


def summary(sql, now):
    results=[]
    for cid,body,due,photo,stopped in sql("""SELECT id,body,due,media IS NOT NULL,stopped
            FROM bloom_campaigns ORDER BY due DESC,id LIMIT 60""").fetchall():
        counts=dict(sql("SELECT status,count(*) FROM bloom_deliveries WHERE campaign=? GROUP BY status",
                        (cid,)).fetchall())
        results.append(dict(id=cid,body=body,due=due,photo=bool(photo),stopped=bool(stopped),counts=counts))
    return dict(audience=sql("SELECT count(*) FROM bloom_news").fetchone()[0],
                campaigns=results, now=stamp(now))


def manage(db, uid, p, now):
    action=p["action"]
    with db.mail() as sql:
        if action=="mailList":
            return summary(sql,now)
        cid=p.get("id")
        require(isinstance(cid,str) and re.fullmatch("[a-f0-9]{32}",cid))
        if action=="mailCancel":
            require(sql("SELECT 1 FROM bloom_campaigns WHERE id=?", (cid,)).fetchone(),"Рассылка не найдена")
            sql("UPDATE bloom_campaigns SET stopped=1 WHERE id=?", (cid,))
            sql("UPDATE bloom_deliveries SET status='skipped' WHERE campaign=? AND status='waiting'", (cid,))
            return summary(sql,now)
        require(action=="mailCreate" and p.get("confirmed") is True,"Подтвердите отправку")
        if sql("SELECT 1 FROM bloom_campaigns WHERE id=?", (cid,)).fetchone():
            return summary(sql,now)
        text=p.get("message")
        require(isinstance(text,str) and 1<=len(text.strip())<=3000 and "\0" not in text,"Введите текст до 3000 символов")
        due=now
        if p.get("when")!="now":
            try:
                due=datetime.strptime(p["when"],"%Y-%m-%dT%H:%M")
            except (TypeError,KeyError,ValueError):
                raise Problem("Укажите дату и время")
            require(now<due<=now+timedelta(days=90),"Выберите будущее время в пределах 90 дней")
        count=sql("SELECT count(*) FROM bloom_news").fetchone()[0]
        require(count>0,"Пока нет подписчиков")
        require(count==p.get("audience"),"Число подписчиков изменилось. Обновите список и проверьте рассылку.",409)
        require(sql("SELECT count(*) FROM bloom_campaigns").fetchone()[0]<60,
                "Достигнут лимит сохранённых рассылок. Завершённые хранятся 30 дней.")
        jpg=decode_photo(p.get("photo"))
        sql("""INSERT INTO bloom_campaigns(id,author,body,due,media,photo) VALUES(?,?,?,?,?,?)""",
            (cid,uid,text.strip(),stamp(due),secrets.token_hex(24) if jpg else None,jpg))
        sql("""INSERT INTO bloom_deliveries(campaign,uid,status,changed)
               SELECT ?,uid,'waiting',? FROM bloom_news""", (cid,stamp(now)))
        return summary(sql,now)


def claim(db, now):
    with db.mail() as sql:
        # Не дублируем запрос, если MAX мог его принять до сбоя процесса.
        sql("UPDATE bloom_deliveries SET status='unknown' WHERE status='sending' AND changed<?",
            (stamp(now-timedelta(minutes=5)),))
        sql("""UPDATE bloom_campaigns SET photo=NULL WHERE photo IS NOT NULL AND due<?
               AND NOT EXISTS(SELECT 1 FROM bloom_deliveries d WHERE d.campaign=bloom_campaigns.id
               AND (d.status IN ('waiting','sending') OR d.changed>=?))""",
            (stamp(now-timedelta(days=1)),stamp(now-timedelta(days=1))))
        sql("DELETE FROM bloom_deliveries WHERE campaign IN (SELECT id FROM bloom_campaigns WHERE due<?)",
            (stamp(now-timedelta(days=30)),))
        sql("DELETE FROM bloom_campaigns WHERE due<?", (stamp(now-timedelta(days=30)),))
        row=sql("""SELECT c.id,d.uid,c.body,c.media FROM bloom_campaigns c
                   JOIN bloom_deliveries d ON d.campaign=c.id JOIN bloom_news n ON n.uid=d.uid
                   WHERE d.status='waiting' AND c.stopped=0 AND c.due<=?
                   ORDER BY c.due,c.id,d.uid LIMIT 1""",(stamp(now),)).fetchone()
        if row:
            sql("UPDATE bloom_deliveries SET status='sending',changed=? WHERE campaign=? AND uid=?",
                (stamp(now),row[0],row[1]))
        return row


def deliver(app, request):
    if not app.ready or app.owner_only:
        return False
    item=claim(app.db,app.now())
    if not item:
        return False
    cid,uid,body,media=item
    attachments=[]
    if media:
        attachments.append(dict(type="image",payload=dict(url=app.base+"/news/"+media+".jpg")))
    def button(title, payload):
        return dict(type="open_app",text=title,web_app=app.bot,payload=payload)
    attachments.append(dict(type="inline_keyboard",payload=dict(buttons=[
        [button("Записаться","new")],[button("Настроить подписку","news")]])))
    status="unknown"
    try:
        answer=request(app.token,"/messages?user_id="+str(int(uid)),
                       dict(text=body,attachments=attachments,notify=True))
        if answer.get("message",{}).get("body",{}).get("mid"):
            status="sent"
    except HTTPError as exc:
        status="failed" if 400<=exc.code<500 else "unknown"
    except Exception:
        pass  # Неизвестный ответ отражается отдельно от подтверждённого отказа.
    with app.db.mail() as sql:
        sql("UPDATE bloom_deliveries SET status=?,changed=? WHERE campaign=? AND uid=?",
            (status,stamp(app.now()),cid,uid))
    return True
