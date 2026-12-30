import io
import json
import hmac
import os
import sys
import time
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root),str(root/".deps")]
from app import App, authenticate
from storage import Local
from salon import Salon, Problem, initial

CFG = dict(BOT_TOKEN="test-only", OWNER_ID="10", BOT_USERNAME="bloom_bot", BOOKING_MODE="public",
           PUBLIC_URL="https://example.test", WEBHOOK_SECRET="x"*32)


def signed(user=20,offset=0):
    obj = {"auth_date":str(int(time.time()+offset)),"user":json.dumps({"id":user,"first_name":"Анна"},
           ensure_ascii=False),"query_id":"a=b+c"}
    message="\n".join(k+"="+obj[k] for k in sorted(obj))
    key=hmac.digest(b"WebAppData",CFG["BOT_TOKEN"].encode(),"sha256")
    obj["hash"]=hmac.digest(key,message.encode(),"sha256").hex()
    return urlencode(obj)


class Bloom(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name)/"salon.sqlite"
        self.store = Local(self.file)
        self.app = App(self.store,CFG)
        self.app.now = lambda: datetime(2026,1,1,9)
        self.slot = dict(service="3",day="2026-01-03",start=600,name="Маникюр с покрытием гель-лаком",price=2200,phone="8 (900) 000-00-01")

    def call(self,action,uid="20",**data):
        def fn(state):
            salon=Salon(state,self.app.now(),(uid,"Клиент"),self.app.owners,"Europe/Moscow","")
            return salon.handle(dict(action=action,**data))
        return self.store.transact(fn)

    def http(self,p,path="/api",secret=""):
        raw=json.dumps(p).encode()
        env={"PATH_INFO":path,"REQUEST_METHOD":"POST","wsgi.input":io.BytesIO(raw),
             "CONTENT_LENGTH":str(len(raw)),"CONTENT_TYPE":"application/json","HTTP_X_MAX_BOT_API_SECRET":secret}
        code=[]
        result=self.app(env,lambda status,h:code.append(int(status[:3])))
        return code[0],json.loads(result[0])

    def test_frame_ancestors(self):
        headers = {}
        self.app({"REQUEST_METHOD":"GET", "PATH_INFO":"/"}, lambda status, items: headers.update(items))
        directives = dict(item.strip().split(" ", 1) for item in headers["Content-Security-Policy"].split(";"))
        self.assertEqual(set(directives["frame-ancestors"].split()), {
            "'self'", "https://web.max.ru", "https://max.ru", "https://noconfig.app", "https://noconfig.lol"})
        self.assertEqual(directives["script-src"], "'self' https://st.max.ru")

    def test_signed_and_roles(self):
        self.assertEqual(self.http(dict(action="state",role="admin"))[0],401)
        code, result=self.http(dict(action="state",role="admin",initData=signed()))
        self.assertEqual(code,200)
        self.assertFalse(result["admin"])
        self.assertEqual(result["name"],"Анна")
        for value in [signed()+"&hash=fake",signed(offset=-4000),signed().replace("20%2C","10%2C"),signed(offset=120)]:
            with self.assertRaises(Problem): authenticate(value, CFG["BOT_TOKEN"])
        self.assertEqual(self.http(dict(action="access",uid="20",grant=True,initData=signed(10)))[0],200)
        self.assertTrue(self.call("state")["admin"])
        self.assertEqual(self.http(dict(action="access",uid="30",grant=True,initData=signed()))[0],403)
        self.http(dict(action="access",uid="20",grant=False,initData=signed(10)))
        self.assertFalse(self.call("state")["admin"])

    @patch("app.max_request")
    def test_public_two_owners(self, send):
        self.app = App(self.store, dict(CFG, OWNER_ID="10,20", ADMIN_MODE="owners"))
        self.app.now = lambda: datetime(2026,1,1,9)
        self.store.transact(lambda state: state["staff"].append("30"))
        code, client = self.http(dict(action="book",initData=signed(30),role="admin",**self.slot))
        self.assertEqual(code,200)
        self.assertFalse(client["admin"] or client["allowStaff"])
        for uid in (10,20,30,40):
            view = self.http(dict(action="state",initData=signed(uid)))[1]
            self.assertEqual(view["admin"],uid in (10,20))
            self.assertEqual(len(view["visits"]),int(uid!=40))
            self.assertEqual(self.http(dict(action="access",uid="40",grant=True,initData=signed(uid)))[0],403)
            self.http(dict(update_type="bot_started",user={"user_id":uid}),"/max",CFG["WEBHOOK_SECRET"])
            rows = send.call_args.args[2]["attachments"][-1]["payload"]["buttons"]
            self.assertEqual([r[0]["payload"] for r in rows],
                             ["new","admin","mail","news"] if uid in (10,20) else ["new","news"])
        self.assertEqual(self.http(dict(action="book",initData=signed(40),**self.slot))[0],409)
        self.assertEqual(self.http(dict(action="book",role="client",**self.slot))[0],401)
        view = self.http(dict(action="state",role="client"))[1]
        self.assertTrue(view["preview"] and view["openBot"])
        self.assertFalse(view["visits"] or view["admin"])

    @patch("app.max_request")
    def test_alerts_and_contact(self,send):
        self.app.owners=frozenset({"10","11"})
        status,result=self.http(dict(action="book",initData=signed(30),**self.slot))
        self.assertEqual(status,200)
        key=result["saved"]
        self.assertTrue(self.app.new_booking.is_set())
        self.assertNotIn("booking_alerts",result)
        self.app.flush_alerts()
        self.app.flush_alerts()
        self.assertEqual([x.args[1] for x in send.call_args_list],["/messages?user_id=10","/messages?user_id=11"])
        for call in send.call_args_list:
            msg=call.args[2]
            self.assertIn('<a href="max://user/30">Анна</a>',msg["text"])
            self.assertIn("03.01.2026 в 10:00",msg["text"])
            self.assertIn("Телефон: +79000000001",msg["text"])
            self.assertEqual(msg["format"],"html")
            self.assertTrue(msg["notify"])
            self.assertEqual(msg["attachments"][0]["payload"]["buttons"][0][0]["payload"],"admin")
        for action in ("write","contact"):
            self.assertEqual(self.http(dict(action=action,id=key,initData=signed(30)))[0],403)
        self.assertEqual(send.call_count,2)
        self.assertEqual(self.http(dict(action="contact",id=key,initData=signed(11)))[0],200)
        self.assertEqual(send.call_args.args[1],"/messages?user_id=11")
        self.assertEqual(self.http(dict(action="write",id=key,message="Добрый день!",uid="500",initData=signed(10)))[0],200)
        self.assertEqual(send.call_args.args[1],"/messages?user_id=30")
        self.assertIn("Добрый день!",send.call_args.args[2]["text"])
        self.assertEqual(self.http(dict(action="write",id=key,message="  ",initData=signed(10)))[0],400)
        self.assertEqual(self.http(dict(action="cancel",id=key,initData=signed(30)))[0],200)
        self.assertEqual(self.http(dict(action="contact",id=key,initData=signed(10)))[0],409)
        self.assertEqual(send.call_count,4)

    @patch("app.max_request")
    def test_alert_retry_after_restart(self,send):
        self.app.owners=frozenset({"10","11"})
        send.side_effect=[OSError(),{},{}]
        self.http(dict(action="book",initData=signed(30),**self.slot))
        self.app.flush_alerts()
        self.app.flush_alerts()
        self.assertEqual(send.call_count,2)
        self.app.db=Local(self.file)
        with patch("app.time.time",return_value=time.time()+180):
            self.app.flush_alerts()
            self.app.flush_alerts()
        self.assertEqual(send.call_count,3)
        self.assertEqual(send.call_args.args[1],"/messages?user_id=10")
        self.assertFalse(self.store.transact(lambda s:s["booking_alerts"]))

    @patch("app.max_request")
    def test_no_alert_cancel_manual(self,send):
        _,r=self.http(dict(action="book",initData=signed(30),**self.slot))
        self.http(dict(action="cancel",id=r["saved"],initData=signed(30)))
        _,r=self.http(dict(action="book",manual=True,client="Мария",initData=signed(10),**self.slot))
        self.app.flush_alerts()
        self.assertEqual(self.http(dict(action="contact",id=r["saved"],initData=signed(10)))[0],400)
        send.assert_not_called()

    def test_concurrent(self):
        def book(i):
            try:
                self.call("book",str(i+100),**self.slot)
                return 200
            except Problem as e:
                return e.status
        with ThreadPoolExecutor(12) as work:
            results=list(work.map(book,range(12)))
        self.assertEqual(sorted(results),[200]+[409]*11)
        self.store=Local(self.file)
        self.assertEqual(len(self.call("state","10")["visits"]),1)
        slots=dict(self.call("slots",service="1")["calendar"][self.slot["day"]])
        self.assertFalse(slots[690])
        self.assertTrue(slots[720])

    def test_privacy_and_move(self):
        key=self.call("book",**self.slot)["saved"]
        self.assertEqual(self.call("state","30")["visits"],[])
        with self.assertRaises(Problem): self.call("cancel","30",id=key)
        self.call("block","10",day=self.slot["day"],start=780,end=900)
        with self.assertRaises(Problem):
            self.call("move",move=key,fromStart=600,fromDay=self.slot["day"],**dict(self.slot,start=720))
        self.assertEqual(self.call("state")["visits"][0]["start"],600)
        self.call("move",move=key,fromStart=600,fromDay=self.slot["day"],**dict(self.slot,start=900))
        self.assertEqual(self.call("state")["visits"][0]["start"],900)
        self.call("cancel",id=key)
        self.assertFalse(self.call("state")["visits"])

    @patch("app.max_request")
    def test_four_bloom_owners(self,send):
        owners=(9001,9002,9003,9004)
        cfg=dict(CFG, BOT_USERNAME="@bloom_demo_bot", OWNER_ID=",".join(map(str,owners)), ADMIN_MODE="owners")
        self.app=App(self.store,cfg)
        self.app.now=lambda:datetime(2026,1,1,9)
        self.store.transact(lambda s:s["staff"].append("77"))
        def api(uid,action,**kw):
            return self.http(dict(initData=signed(uid),action=action,**kw))
        code,data=api(30,"book",**self.slot)
        self.assertEqual(code,200)
        key=data["saved"]
        self.app.flush_alerts()
        self.assertCountEqual([c.args[1] for c in send.call_args_list], [f"/messages?user_id={u}" for u in owners])
        for uid in owners:
            code,view=api(uid,"state")
            self.assertEqual(code,200)
            self.assertTrue(view["admin"] and view["owner"])
            self.assertFalse(view["allowStaff"])
            self.assertEqual(view["visits"][0]["id"],key)
            self.assertEqual(view["visits"][0]["phone"],"+79000000001")
            self.assertEqual(api(uid,"mailList")[0],200)
            self.assertEqual(api(uid,"contact",id=key)[0],200)
            self.assertEqual(api(uid,"write",id=key,message="Тест")[0],200)
            self.assertEqual(api(uid,"access",uid_to_add="77")[0],403)
            self.assertEqual(api(uid,"hours",opening=600,closing=1200,days=list(range(7)))[0],200)
            self.assertEqual(api(uid,"activate",id="2",active=True)[0],200)
            manual=dict(self.slot,start=780,manual=True,client="Тест")
            del manual["phone"]
            status,created=api(uid,"book",**manual)
            self.assertEqual(status,200)
            self.assertEqual(api(uid,"cancel",id=created["saved"])[0],200)
            self.http(dict(update_type="bot_started",user={"user_id":uid}),"/max",cfg["WEBHOOK_SECRET"])
            rows=send.call_args.args[2]["attachments"][-1]["payload"]["buttons"]
            self.assertEqual([r[0]["payload"] for r in rows],["new","admin","mail","news"])
        for uid in (77,9005,9006):
            view=api(uid,"state",role="admin")[1]
            self.assertFalse(view["admin"] or view["visits"])
            self.assertEqual(api(uid,"activate",id="2",active=True)[0],403)
            self.assertEqual(api(uid,"mailList")[0],403)
            self.assertEqual(api(uid,"contact",id=key)[0],403)

    def test_required_phone_no_side_effects(self):
        data=dict(self.slot,action="book",initData=signed(30))
        del data["phone"]
        self.assertEqual(self.http(data)[0],400)
        for invalid in ("","---","123","8900000000a","+1 900 000 00 01","8"*12,{},None):
            self.assertEqual(self.http(dict(data,phone=invalid))[0],400)
        self.assertEqual(self.http(dict(data,manual=True,client="Тест"))[0],403)
        self.assertFalse(self.app.new_booking.is_set())
        self.assertFalse(self.store.transact(lambda s:s["visits"] or s.get("client_alerts") or s.get("booking_alerts")))

    def test_phone_read_access_and_move(self):
        self.app.owners=frozenset({"10","11"})
        self.store.transact(lambda state:state["staff"].append("12"))
        for phone in ("+7 (900) 000-00-01","8 900 000 00 01","79000000001","9000000001"):
            code,r=self.http(dict(self.slot,phone=phone,action="book",initData=signed(30)))
            self.assertEqual(code,200)
            for uid in (30,10,11,12,42):
                view=self.http(dict(action="state",initData=signed(uid)))[1]
                self.assertEqual("+79000000001" in json.dumps(view),uid in (30,10,11))
                if uid==12:self.assertNotIn("phone",view["visits"][0])
            code,moved=self.http(dict(self.slot,action="move",move=r["saved"],initData=signed(10),
                                       fromStart=600,fromDay=self.slot["day"],start=780,phone="9000000003"))
            self.assertEqual(code,200)
            self.assertEqual(moved["visits"][0]["phone"],"+79000000001")
            self.http(dict(action="cancel",id=r["saved"],initData=signed(30)))

    def test_previous_visit_without_phone(self):
        key=self.call("book",**self.slot)["saved"]
        self.store.transact(lambda state:state["visits"][0].pop("phone"))
        move=dict(self.slot,move=key,fromStart=600,fromDay=self.slot["day"],start=780)
        del move["phone"]
        result=self.call("move",**move)
        self.assertNotIn("phone",result["visits"][0])
        self.assertEqual(result["visits"][0]["start"],780)

    def test_duration_internal_only(self):
        self.call("service","10",id="3",name=self.slot["name"],price=2200,group=0)
        self.assertNotIn("minutes",self.call("slots",service="3"))
        for uid in ("10","20"):
            self.assertTrue(all("minutes" not in s for s in self.call("state",uid)["services"]))
        row=self.call("book",**self.slot)["visits"][0]
        self.assertNotIn("minutes",row)
        self.assertNotIn("end",row)
        self.assertEqual(self.store.transact(lambda s:s["visits"][0]["end"]),720)
        slots=dict(self.call("slots",service="1")["calendar"][self.slot["day"]])
        self.assertFalse(slots[690])
        self.assertTrue(slots[720])

    def test_catalog(self):
        services=self.call("state")["services"]
        self.assertEqual([x["price"] for x in services],[900,1100,2200,1000,1600,2200,2700,2300,3100,
            4400,4900,5900,3200,2700,200,300,200,200,0,2000,2200,2500,2800,1500,800,600,1300,500,800,1300,500,600])
        with self.assertRaises(Problem): self.call("activate",id="3",active=False)
        self.call("service","10",group=0,id="3",name=self.slot["name"],price=100,minutes=30)
        with self.assertRaises(Problem): self.call("book",**self.slot)
        self.call("activate","10",id="3",active=False)
        self.assertEqual(len(self.call("state")["services"]),31)
        with self.assertRaises(Problem): self.call("slots",service="3")

    def test_whole_day(self):
        self.call("block","10",day=self.slot["day"],start=600,end=1200)
        self.assertFalse(any(free for _,free in self.call("slots",service="3")["calendar"][self.slot["day"]]))
        with self.assertRaises(Problem): self.call("book",**self.slot)
        key=self.call("state","10")["visits"][0]["id"]
        self.call("cancel","10",id=key)
        self.call("book",**self.slot)

    def test_hours(self):
        self.call("hours","10",days=[0,1,2,3,4],opening=600,closing=1200)
        for day,start in [("2026-01-03",600),("2026-01-02",1110),("2025-12-30",600),("2026-01-02",620)]:
            with self.assertRaises(Problem): self.call("book",**dict(self.slot,day=day,start=start))

    @patch("app.max_request")
    def test_start(self,send):
        body=dict(update_type="bot_started",user={"user_id":20})
        self.assertEqual(self.http(body,"/max")[0],403)
        send.assert_not_called()
        self.assertEqual(self.http(body,"/max",CFG["WEBHOOK_SECRET"])[0],200)
        args=send.call_args.args
        self.assertEqual(args[1],"/messages?user_id=20")
        img,kb=args[2]["attachments"]
        self.assertEqual(img["payload"]["url"],"https://example.test/bloom.jpg")
        self.assertEqual(kb["payload"]["buttons"][0][0]["type"],"open_app")

    @patch("app.max_request")
    def test_receipt_and_timeline(self,send):
        data=dict(self.slot,day="2026-01-08",action="book",initData=signed(30))
        code,state=self.http(data)
        self.assertEqual(code,200)
        self.assertNotIn("client_alerts",state)
        self.assertEqual(self.http(dict(data,initData=signed(31)))[0],409)
        self.app.db=Local(self.file)
        with ThreadPoolExecutor(4) as workers:
            list(workers.map(lambda _:self.app.flush_clients(),range(4)))
        self.assertEqual(send.call_count,1)
        for day in range(1,10):
            for hour in (7,8,9,13,17,21):
                self.app.now=lambda:datetime(2026,1,day,hour)
                self.app.tick()
                self.app.tick()
            self.assertEqual(send.call_count,1+max(0,min(3,day-5)))
        for call,word,image in zip(send.call_args_list,("подтверждена","Послезавтра","Завтра","Сегодня"),
                                   ("confirm",None,"tomorrow","today")):
            _,target,body=call.args
            self.assertEqual(target,"/messages?user_id=30")
            self.assertTrue(body["notify"])
            self.assertIn(word,body["text"])
            self.assertIn("8 января",body["text"])
            self.assertIn("10:00",body["text"])
            self.assertNotIn("12:00",body["text"])
            self.assertNotIn("+79000000001",body["text"])
            self.assertIn("2 200 ₽",body["text"])
            attachments=body["attachments"]
            if image:
                self.assertEqual(attachments[0]["payload"]["url"],"https://example.test/bloom-"+image+".jpg")
            else:
                self.assertEqual(len(attachments),1)
            row=attachments[-1]["payload"]["buttons"][0]
            self.assertEqual([b["payload"] for b in row],["mine","move_"+state["saved"]])

    @patch("app.max_request")
    def test_changed_before_delivery(self,send):
        _,r=self.http(dict(action="book",initData=signed(31),**self.slot))
        key=r["saved"]
        move=dict(self.slot,action="move",move=key,fromStart=600,fromDay=self.slot["day"],
                  day="2026-01-04",start=840,initData=signed(10))
        self.assertEqual(self.http(move)[0],200)
        self.app.flush_clients()
        self.assertEqual(send.call_count,1)
        self.assertEqual(send.call_args.args[1],"/messages?user_id=31")
        self.assertIn("перенесена",send.call_args.args[2]["text"])
        self.assertIn("4 января",send.call_args.args[2]["text"])
        self.assertIn("14:00",send.call_args.args[2]["text"])
        self.assertEqual(self.http(dict(action="cancel",id=key,initData=signed(10)))[0],200)
        self.app.flush_clients()
        self.app.now=lambda:datetime(2026,1,3,9)
        self.app.tick()
        self.assertEqual(send.call_count,2)
        self.assertIn("отменена",send.call_args.args[2]["text"])
        self.assertEqual(send.call_args.args[2]["attachments"][0]["payload"]["buttons"][0][0]["payload"],"new")

    @patch("app.max_request")
    def test_same_day_and_manual(self,send):
        self.http(dict(self.slot,action="book",initData=signed(31),day="2026-01-01",start=1080))
        self.http(dict(self.slot,action="book",manual=True,client="Клиент",initData=signed(10)))
        self.app.flush_clients()
        self.app.now=lambda:datetime(2026,1,1,17)
        self.app.tick()
        self.app.now=lambda:datetime(2026,1,3,8)
        self.app.tick()
        self.assertEqual(send.call_count,1)

    @patch("app.max_request")
    def test_receipt_retry_and_photo_rejected(self,send):
        from urllib.error import HTTPError
        self.http(dict(self.slot,action="book",initData=signed(31)))
        send.side_effect=[OSError(),HTTPError("test",400,"attachment",{},None),{}]
        self.app.flush_clients()
        self.app.flush_clients()
        self.assertEqual(send.call_count,1)
        with patch("app.time.time",return_value=time.time()+180):
            self.app.flush_clients()
            self.app.flush_clients()
        self.assertEqual(send.call_count,3)
        self.assertEqual(send.call_args.args[2]["attachments"][0]["type"],"inline_keyboard")
        self.assertFalse(self.store.transact(lambda state:state["client_alerts"]))

    @patch("app.max_request")
    def test_daily(self,send):
        key=self.call("book",**self.slot)["saved"]
        self.app.tick()
        send.assert_not_called()
        for d in [2,3]:
            self.app.now=lambda:datetime(2026,1,d,8)
            self.app.tick()
            self.app.tick()
            self.assertEqual(send.call_count,d-1)
        self.call("cancel",id=key)
        self.app.tick()
        self.assertEqual(send.call_count,2)

    @patch("app.max_request")
    def test_cancel_before_reminder(self,send):
        key=self.call("book",**self.slot)["saved"]
        self.call("cancel",id=key)
        self.app.now=lambda:datetime(2026,1,2,8)
        self.app.tick()
        send.assert_not_called()

    def test_preview(self):
        self.app=App(self.store,{})
        self.assertTrue(self.http(dict(action="state"))[1]["preview"])
        self.assertEqual(self.http(dict(action="book",**self.slot))[0],503)

    def test_owner_only(self):
        self.app.owner_only = True
        self.app.owners = frozenset()
        self.assertEqual(self.http(dict(action="book",initData=signed(10),**self.slot))[0],403)
        self.app.owners = frozenset({"10"})
        for raw in ("", signed(20)):
            self.assertTrue(self.http(dict(action="state",initData=raw))[1]["preview"])
            for action in ("book","access","cancel","hours","move","block"):
                self.assertEqual(self.http(dict(action=action,initData=raw,role="admin",**self.slot))[0],403)
        self.assertEqual(self.http(dict(action="access",uid="20",grant=True,initData=signed(10)))[0],403)
        code,state=self.http(dict(action="book",initData=signed(10),**self.slot))
        self.assertEqual(code,200)
        self.assertTrue(state["owner"])
        self.assertEqual(self.http(dict(action="state",initData=signed(20)))[1]["visits"],[])

    @patch("app.max_request")
    def test_owner_onboarding(self,send):
        self.app=App(self.store,dict(CFG,BOOKING_MODE="owner",OWNER_ID=""))
        start=dict(update_type="bot_started",user={"user_id":20})
        self.assertEqual(self.http(start,"/max",CFG["WEBHOOK_SECRET"])[0],200)
        self.assertEqual(send.call_args.args[2],{"text":"Ваш ID в MAX: 20"})
        self.assertFalse(self.app.owners)
        self.app.owners=frozenset({"10"})
        self.http(start,"/max",CFG["WEBHOOK_SECRET"])
        self.assertNotIn("attachments",send.call_args.args[2])
        start["user"]["user_id"]=10
        self.http(start,"/max",CFG["WEBHOOK_SECRET"])
        self.assertIn("attachments",send.call_args.args[2])

    @patch("app.max_request")
    def test_two_owners(self,send):
        self.app = App(self.store, dict(CFG, BOOKING_MODE="owner", OWNER_ID="10, 20"))
        self.app.now = lambda: datetime(2026,1,1,9)
        for uid,start in [(10,600),(20,780)]:
            data=dict(self.slot,start=start,action="book",initData=signed(uid))
            code,view=self.http(data)
            self.assertEqual(code,200)
            self.assertTrue(view["admin"] and view["owner"])
            body=dict(update_type="bot_started",user={"user_id":uid})
            self.http(body,"/max",CFG["WEBHOOK_SECRET"])
            self.assertIn("attachments",send.call_args.args[2])
            self.assertEqual(send.call_args.args[1],f"/messages?user_id={uid}")
        for uid in (10,20):
            self.assertEqual(len(self.http(dict(action="state",initData=signed(uid)))[1]["visits"]),2)
            self.assertEqual(self.http(dict(action="access",uid="30",grant=True,initData=signed(uid)))[0],403)
        for uid in (1,2,1020,30):
            state=self.http(dict(action="state",initData=signed(uid)))[1]
            self.assertTrue(state["preview"])
            self.assertFalse(state["visits"] or state["admin"] or state["owner"])
            self.assertEqual(self.http(dict(action="book",initData=signed(uid),**self.slot))[0],403)
        self.app.flush_clients()
        self.assertCountEqual([c.args[1] for c in send.call_args_list if "подтверждена" in c.args[2].get("text","")],
                              ["/messages?user_id=10","/messages?user_id=20"])
        send.reset_mock()
        self.app.now=lambda:datetime(2026,1,2,8)
        self.app.tick()
        self.app.tick()
        self.assertCountEqual([c.args[1] for c in send.call_args_list],["/messages?user_id=10","/messages?user_id=20"])

    @patch("app.max_request")
    def test_owner_reminders(self,send):
        self.app.owner_only=True
        self.call("book",**self.slot)
        self.call("book","10",**dict(self.slot,start=780))
        self.app.now=lambda:datetime(2026,1,2,8)
        self.app.tick()
        self.app.tick()
        send.assert_called_once()
        self.assertEqual(send.call_args.args[1],"/messages?user_id=10")

    @patch("app.max_request")
    def test_scheduled_wakeup(self, send):
        self.call("book", **self.slot)
        self.app.now = lambda: datetime(2026,1,2,8)
        self.app.scheduler_key = "private-test-value"
        self.assertEqual(self.http({}, "/reminders")[0],403)
        send.assert_not_called()
        env = dict(PATH_INFO="/reminders", REQUEST_METHOD="GET",
                   HTTP_X_NOCONFIG_SCHEDULER_KEY=self.app.scheduler_key)
        self.assertTrue(self.app.dispatch(env)["ok"])
        self.app.tick()
        send.assert_called_once()
