import base64
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import Mock, patch
from urllib.error import HTTPError

import test_bloom as fixture
from storage import Local
import mailing


class Mailing(unittest.TestCase):

    http=fixture.Bloom.http

    def setUp(self):
        fixture.Bloom.setUp(self)
        self.app.owners=frozenset(("10","11"))
        self.clock=datetime(2026,1,1,9)
        self.app.now=lambda:self.clock
        self.send=Mock(return_value={"message":{"body":{"mid":"simulated"}}})
        self.job=dict(id="a"*32,message="Весна!\nЖдём вас 🌸",when="2026-01-02T13:00",
                      audience=1,confirmed=True)
        self.photo=(fixture.root/"public/bloom-today.jpg").read_bytes()
        self.uri="data:image/jpeg;base64,"+base64.b64encode(self.photo).decode()

    def api(self,action,uid=10,**data):
        return self.http(dict(action=action,initData=fixture.signed(uid),**data))

    def consent(self,uid=20,enabled=True):
        self.assertEqual(self.api("news",uid,enabled=enabled),(200,dict(subscribed=enabled)))

    def create(self,**change):
        return self.api("mailCreate",**dict(self.job,**change))

    def run_one(self):
        return mailing.deliver(self.app,self.send)

    def test_explicit_and_private(self):
        self.assertEqual(self.create()[0],400)
        self.assertEqual(self.api("book",20,**self.slot)[0],200)
        self.assertEqual(self.api("mailList")[1]["audience"],0)
        self.consent()
        self.consent()
        self.assertEqual(self.api("mailList",11)[1]["audience"],1)
        self.assertTrue(self.api("state",20)[1]["subscribed"])
        self.assertFalse(self.api("state",21)[1]["subscribed"])
        self.store.transact(lambda state:state["staff"].append("20"))
        for action in ("mailList","mailCreate","mailCancel"):
            self.assertEqual(self.api(action,20,role="admin",**self.job)[0],403)
        self.assertEqual(self.http(dict(action="mailList",role="admin"))[0],401)
        self.assertEqual(self.api("news",20,enabled="false")[0],400)
        self.assertEqual(self.create(confirmed=False)[0],400)
        self.assertEqual(self.create(audience=4)[0],409)
        self.assertEqual(self.create(when="2026-01-01T08:59")[0],400)
        self.assertEqual(self.create(when="2027-01-01T12:00")[0],400)
        self.assertEqual(self.create(message="  ")[0],400)
        self.assertEqual(self.create(photo="data:image/jpeg;base64,xxx")[0],400)
        self.assertEqual(self.create(photo="https://example.test/")[0],400)
        self.assertFalse(self.run_one())

    def test_image_schedule_restart_and_duplicate(self):
        self.consent()
        for _ in range(2):
            code,data=self.create(photo=self.uri)
            self.assertEqual(code,200)
            self.assertEqual(len(data["campaigns"]),1)
        self.app.db=Local(self.file)
        self.consent(21)
        self.clock=datetime(2026,1,2,12,59,59)
        self.assertFalse(self.run_one())
        self.clock=datetime(2026,1,2,13)
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(lambda i:self.run_one(),range(4))),1)
        self.send.assert_called_once()
        token,path,body=self.send.call_args.args
        self.assertEqual(path,"/messages?user_id=20")
        self.assertEqual(body["text"],self.job["message"])
        photo,keyboard=body["attachments"]
        self.assertEqual([r[0]["payload"] for r in keyboard["payload"]["buttons"]],["new","news"])
        url=photo["payload"]["url"]
        self.assertTrue(url.startswith("https://example.test/news/"))
        env={"REQUEST_METHOD":"GET","PATH_INFO":url.removeprefix(self.app.base)}
        self.assertEqual(self.app.dispatch(env),("image/jpeg",self.photo))
        self.assertEqual(self.api("mailList",11)[1]["campaigns"][0]["counts"],{"sent":1})
        self.clock=datetime(2026,1,4,13)
        self.assertFalse(self.run_one())
        with self.assertRaises(fixture.Problem):self.app.dispatch(env)

    @patch("app.max_request")
    def test_stop_and_cancel(self,bot):
        self.consent()
        self.consent(21)
        self.assertEqual(self.create(when="now",audience=2)[0],200)
        cmd=dict(update_type="message_created",message=dict(recipient=dict(chat_type="dialog"),
                 sender=dict(user_id=20),body=dict(text="/stop")))
        self.assertEqual(self.http(cmd,"/max",fixture.CFG["WEBHOOK_SECRET"])[0],200)
        self.assertFalse(self.api("state",20)[1]["subscribed"])
        self.consent()
        self.assertTrue(self.run_one())
        self.assertEqual(self.send.call_args.args[1],"/messages?user_id=21")
        self.assertFalse(self.run_one())
        self.assertEqual(self.create(id="b"*32,audience=2,when="now")[0],200)
        code,view=self.api("mailCancel",11,id="b"*32)
        self.assertEqual(code,200)
        self.assertEqual(next(c for c in view["campaigns"] if c["stopped"])["counts"],{"skipped":2})
        self.assertFalse(self.run_one())
        self.send.assert_called_once()

    def test_no_blind_retry(self):
        self.consent()
        self.consent(21)
        self.assertEqual(self.create(when="now",audience=2)[0],200)
        self.send.side_effect=[TimeoutError(),HTTPError("",403,"denied",{},None)]
        self.assertTrue(self.run_one())
        self.assertTrue(self.run_one())
        self.assertFalse(self.run_one())
        self.assertEqual(self.api("mailList")[1]["campaigns"][0]["counts"],{"unknown":1,"failed":1})
