import json, socket, subprocess, sys, tempfile, threading, secrets
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from wsgiref.simple_server import make_server, WSGIRequestHandler
from playwright.sync_api import sync_playwright, expect
import os, shutil
root = Path(__file__).resolve().parents[1]
out = root / "artifacts"
out.mkdir(exist_ok=True)
sys.path[:0] = [str(root/"tests"),str(root),str(root/".deps")]
from test_bloom import App, signed, CFG, Bloom
from storage import Postgres
def pg_tool(name):
    exe=shutil.which(name,path=os.environ.get("PG_BIN") or os.getenv("PATH"))
    if not exe:
        sys.exit(f"PostgreSQL: {name} not found. Set PG_BIN to your PostgreSQL bin directory.")
    return exe

class Quiet(WSGIRequestHandler):
    def log_message(self,*a): pass

def verify(url):
    fixture=Bloom()
    app=fixture.app=App(Postgres(url),dict(CFG, OWNER_ID="9001,9002,9003,9004",ADMIN_MODE="owners"))
    app.now=lambda:datetime(2026,1,1,9)
    def book(uid):
        return fixture.http(dict(action="book",initData=signed(uid),service="1",name="Гигиенический маникюр",
                                 phone="9000000002",price=900,day="2026-01-03",start=600))[0]
    with ThreadPoolExecutor(12) as pool:
        results=list(pool.map(book,range(40,52)))
    assert sorted(results)==[200]+[409]*11,results
    app.db=Postgres(url)
    print("Postgres: 12 requests, 1 saved, 11 busy; reopened")
    with make_server("127.0.0.1",0,app,handler_class=Quiet) as server, sync_playwright() as pw:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch()
        def page(uid,mode="",w=360):
            p=browser.new_page(viewport=dict(width=w,height=810))
            p.set_default_timeout(4500)
            mock=dict(initData=signed(uid) if uid else "",initDataUnsafe=dict(start_param=mode))
            p.route("https://st.max.ru/**",lambda r:r.fulfill(content_type="application/javascript",
                    body="window.WebApp="+json.dumps(mock)))
            p.goto("http://127.0.0.1:"+str(server.server_port)+"/")
            p.locator("h1").wait_for()
            return p
        import mailing
        from unittest.mock import Mock
        client=page(110,"news",320)
        expect(client.locator('[data-go="tab:mail"]')).to_have_count(0)
        owner=page(9003,"mail",360)
        expect(owner.locator('.panel h3')).to_contain_text("Подписчики: 0")
        client.locator('[data-go="news:on"]').click()
        expect(client.locator('[data-go="news:off"]')).to_be_visible()
        owner.locator('.plain[data-go="tab:mail"]').click()
        expect(owner.locator('.panel h3')).to_contain_text("Подписчики: 1")
        owner.locator('[data-go="compose"]').click()
        owner.locator('textarea').fill("В BLOOM освободилось время 🌸\nЗавтра в 15:00 ждём вас на маникюр.")
        owner.locator('#photo').set_input_files(str(root/"public/bloom-tomorrow.jpg"))
        expect(owner.locator('#cover')).to_be_visible()
        owner.locator('[value="later"]').check()
        owner.locator('[name="when"]').fill("2026-01-03T13:00")
        assert owner.evaluate("document.body.scrollWidth")<=360
        owner.screenshot(path=str(out/"compose.png"),full_page=True)
        owner.locator('#compose .primary').click()
        expect(owner.locator('dialog .mail-cover')).to_be_visible()
        expect(owner.locator('dialog strong')).to_contain_text("03.01.2026 в 13:00 МСК")
        owner.screenshot(path=str(out/"preview.png"))
        owner.locator('#mailCreate .primary').click()
        expect(owner.locator('.mail-item')).to_contain_text("Запланирована")
        sender=Mock(return_value={'message':{'body':{'mid':'test'}}})
        assert not mailing.deliver(app,sender)
        other_owner=page(9004,"mail",320)
        other_owner.locator('[data-go^="stopMail:"]').click()
        other_owner.locator('#mailCancel .primary').click()
        expect(other_owner.locator('.mail-item')).to_contain_text("Остановлена")
        owner.locator('[data-go="compose"]').click()
        owner.locator('textarea').fill("Тест только локально")
        owner.locator('#photo').set_input_files(str(root/"public/bloom-confirm.jpg"))
        expect(owner.locator('#cover')).to_be_visible()
        owner.locator('#compose .primary').click()
        owner.locator('#mailCreate .primary').click()
        expect(owner.locator('.mail-item')).to_have_count(2)
        app.db=Postgres(url)
        assert mailing.deliver(app,sender)
        assert not mailing.deliver(app,sender)
        sender.assert_called_once()
        assert sender.call_args.args[1]=="/messages?user_id=110"
        link=sender.call_args.args[2]["attachments"][0]["payload"]["url"]
        response=owner.request.get("http://127.0.0.1:"+str(server.server_port)+link.removeprefix(app.base))
        assert response.ok and response.body().startswith(b"\xff\xd8")
        owner.locator('.plain[data-go="tab:mail"]').click()
        expect(owner.locator(".mail-item").last).to_contain_text("Принято MAX: 1")
        client.locator('[data-go="news:off"]').click()
        expect(client.locator('[data-go="news:on"]')).to_be_visible()
        print("Mail: UI+PostgreSQL OK. Subscribe, add photo, preview, schedule, cancel as co-owner, immediate send (mock), unsubscribe.",flush=True)
        for screen in [client,owner,other_owner]:screen.close()

        guest=page(None)
        expect(guest.locator("a.manage")).to_contain_text("MAX")
        for uid in (9001,9002,9003,9004):
            p=page(uid,w=320)
            expect(p.locator("h1")).to_have_text("Админ-панель")
            expect(p.locator("article")).to_contain_text("Анна")
            expect(p.locator('a.call-client')).to_have_count(1)
            expect(p.locator('[data-go="tab:mail"]')).to_be_visible()
            expect(p.locator('[data-go^="write:"]')).to_be_visible()
            expect(p.locator('[data-go="tab:access"]')).to_have_count(0)
            expect(p.locator('[data-go="tab:schedule"]')).to_have_text("Заявки (1)")
            assert p.evaluate("document.body.scrollWidth")<=320
        p.screenshot(path=str(out/"admin.png"),full_page=True)
        first=page(9001,"new",320)
        expect(first.locator("button.manage")).to_contain_text("Админ-панель")
        assert first.locator("button.manage").evaluate("el=>parseFloat(getComputedStyle(el).fontSize)")>=14
        first.locator("button.manage").click()
        expect(first.locator("article")).to_have_count(1)
        client=page(100,"admin")
        expect(client.locator("button.manage")).to_have_count(0)
        client.screenshot(path=str(out/"catalog.png"),full_page=True)
        client.locator('[data-go="pick:1"]').click()
        client.locator('[data-go="date:2026-01-03"]').click()
        expect(client.locator('[data-go="slot:600"]')).to_be_disabled()
        client.screenshot(path=str(out/"calendar.png"),full_page=True)
        client.locator('[data-go="slot:720"]').click()
        client.locator('[data-go="continue"]').click()
        phone=client.locator('#book [name="phone"]')
        expect(phone).to_be_visible()
        assert phone.evaluate("e=>e.required && e.type==='tel'")
        client.locator("#book button.primary").click()
        assert phone.evaluate("e=>!e.validity.valid")
        phone.fill('123')
        client.locator("#book button.primary").click()
        expect(client.locator('#phoneError')).to_contain_text("Проверьте номер")
        phone.fill('+7 (900) 000-00-01')
        assert '13:00' not in client.locator('#book').inner_text()
        client.screenshot(path=str(out/"confirm.png"),full_page=True)
        client.locator("#book button.primary").click()
        expect(client.locator("h1")).to_have_text("Запись подтверждена")
        for owner in (first,p):
            owner.locator('[data-go="admin"]').click()
            expect(owner.locator("article")).to_have_count(2)
            expect(owner.locator('a[href="tel:+79000000001"]')).to_have_count(1)
            assert owner.evaluate("document.body.scrollWidth")<=320
        p.screenshot(path=str(out/"contacts.png"),full_page=True)
        print("Phone: empty + invalid blocked, valid saved, tel links verified for both owners, 320px OK")
        from unittest.mock import patch
        with patch("app.max_request") as mx:
            app.flush_clients()
            calls=[c for c in mx.call_args_list if c.args[1]=="/messages?user_id=100"]
            assert len(calls)==1, len(calls)
            actions=calls[0].args[2]["attachments"][-1]["payload"]["buttons"][0]
            assert [a["text"] for a in actions]==["Мои записи","Перенести"]
            mine=page(100,actions[0]["payload"])
            expect(mine.locator("article")).to_have_count(1)
            other=page(101,actions[1]["payload"])
            expect(other.locator("article")).to_have_count(0)
            expect(other.locator("h1")).to_have_text("Мои записи")
            move=page(100,actions[1]["payload"])
            expect(move.locator("h1")).to_have_text("Перенести запись")
            move.locator('.slot:not(:disabled)').last.click()
            move.locator('[data-go="continue"]').click()
            expect(move.locator('[name=phone]')).to_have_count(0)
            move.locator('#book button.primary').click()
            expect(move.locator("h1")).to_have_text("Запись перенесена")
            app.flush_clients()
            assert "перенесена" in mx.call_args.args[2]["text"]
            mine.reload()
            expect(mine.locator("article")).to_contain_text("+7 (900) 000-00-01")
            mine.locator('[data-go^="cancel:"]').click()
            mine.locator('dialog .primary').click()
            expect(mine.locator('.empty')).to_contain_text("пока нет")
            app.flush_clients()
            assert 'отменена' in mx.call_args.args[2]['text']
            expired=page(100,actions[1]['payload'])
            expect(expired.locator("h1")).to_have_text("Мои записи")
            print("UI: confirmation -> mine, move, cancel, invalid/foreign links OK",flush=True)
            cat=page(101,"new",390)
            seen=set()
            for group in range(7):
                cat.locator(f'[data-go="group:{group}"]').click()
                buttons=cat.locator('button.service').evaluate_all("bs=>bs.map(b=>b.dataset.go)")
                assert buttons
                for action in buttons:
                    cat.locator(f'[data-go="{action}"]').click()
                    expect(cat.locator("h1")).to_have_text("Выберите дату и время")
                    expect(cat.locator('.duration')).to_have_count(0)
                    expect(cat.locator('.slot:not(:disabled)').first).to_be_visible()
                    if not seen:
                        cat.locator('[data-go="next"]').click()
                        expect(cat.locator('.month')).to_contain_text("Февраль")
                        cat.locator('[data-go="prev"]').click()
                        expect(cat.locator('.month')).to_contain_text("Январь")
                    cat.locator('[data-go="services"]').last.click()
                    seen.add(action)
            assert len(seen)==32,len(seen)
            print("UI: opened 32/32 service cards, 7 groups, calendar next/prev and slots OK",flush=True)
        browser.close()
        server.shutdown()
        print("UI: OK, MAX simulated; 4 owners, guest, client, busy; both new owners manage mail")

with tempfile.TemporaryDirectory() as tmp:
    db=Path(tmp)/"pg"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    password=secrets.token_hex(24)
    pwfile=Path(tmp)/"pgpass"
    pwfile.write_text(password)
    subprocess.run([pg_tool("initdb"),"-D",db,"-U","postgres","-E","UTF8","--locale=C",
                    "--auth=scram-sha-256","--pwfile",pwfile],check=True,stdout=subprocess.DEVNULL)
    ctl=[pg_tool("pg_ctl"),"-D",db,"-w"]
    subprocess.run(ctl+["-l",str(Path(tmp)/"test.log"),"-o",f"-h 127.0.0.1 -p {port} -N 8","start"],check=True)
    try:
        verify(f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres")
    finally:
        subprocess.run(ctl+["stop","-m","fast"],check=True)
