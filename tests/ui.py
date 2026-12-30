import sys
import tempfile
import threading
from pathlib import Path
from wsgiref.simple_server import make_server, WSGIRequestHandler
from playwright.sync_api import sync_playwright, expect
root=Path(__file__).resolve().parents[1]
(root/"artifacts").mkdir(exist_ok=True)
sys.path[:0]=[str(root),str(root/".deps")]
from app import App
from storage import Local

class Quiet(WSGIRequestHandler):
    def log_message(self,*a): pass

def click(p, go):
    p.locator('[data-go="'+go+'"]:visible').first.click()

with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    server=make_server("127.0.0.1",0,App(Local(Path(folder)/"test.sqlite"),{},True),handler_class=Quiet)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    url="http://127.0.0.1:"+str(server.server_port)
    browser=pw.chromium.launch()
    errors=[]
    def load(role="client",width=390):
        p=browser.new_page(viewport=dict(width=width,height=844))
        p.set_default_timeout(4000)
        p.on("pageerror",lambda e: errors.append(str(e)))
        p.goto(url+"/?role="+role,wait_until="networkidle")
        assert p.locator("body").evaluate("b=>b.scrollWidth")<=width
        return p
    p=load()
    p.locator("input[type=search]").fill("ресниц")
    assert p.locator("button.service").count()==13
    click(p,"group:1")
    expect(p.locator("button.service")).to_have_count(4)
    click(p,"group:0")
    click(p,"pick:3")
    p.locator(".date:not(:disabled)").nth(1).click()
    chosen=p.locator('.date.selected').get_attribute('data-go')
    slot=p.locator('.slot:not(:disabled)').first.get_attribute('data-go')
    click(p,slot)
    click(p,'continue')
    p.locator('#book [name=phone]').fill('8 900 000 00 01')
    p.locator('#book button.primary').click()
    expect(p.locator('h1')).to_have_text("Запись подтверждена")
    q=load('other',320)
    click(q,'pick:1')
    click(q,chosen)
    expect(q.locator('[data-go="'+slot+'"]')).to_be_disabled()
    assert q.locator('.slot.busy').count()>=4
    q.screenshot(path="artifacts/calendar.png",full_page=True)
    click(q,'mine')
    expect(q.locator('.empty')).to_contain_text("пока нет")
    click(p,'mine')
    p.locator('[data-go^="move:"]').click()
    p.locator('.slot:not(:disabled)').last.click()
    click(p,'continue')
    p.locator('#book button.primary').click()
    expect(p.locator('h1')).to_have_text("Запись перенесена")
    admin=load("admin",1100)
    expect(admin.locator('article')).to_contain_text("Анна")
    expect(admin.locator('a.call-client')).to_have_attribute('href','tel:+79000000001')
    admin.locator('[data-go^="contact:"]').click()
    expect(admin.locator('#notice')).to_contain_text("Демо")
    admin.locator('[data-go^="write:"]').click()
    admin.locator('textarea').fill("Здравствуйте!")
    admin.locator('dialog .primary').click()
    expect(admin.locator('dialog')).not_to_be_visible()
    expect(p.locator('[data-go^="write:"]')).to_have_count(0)
    click(admin,'manual')
    click(admin,'pick:1')
    admin.locator('.slot:not(:disabled)').first.click()
    click(admin,'continue')
    admin.locator('input[name=client]').fill('Мария')
    admin.locator('#book button.primary').click()
    expect(admin.locator('h1')).to_have_text("Запись подтверждена")
    click(admin,'admin')
    expect(admin.locator('article')).to_have_count(2)
    expect(admin.locator('[data-go^="contact:"]')).to_have_count(1)
    click(admin,'tab:catalog')
    click(admin,'edit')
    expect(admin.locator('[name=minutes]')).to_have_count(0)
    admin.locator('[name=name]').fill('Тест')
    admin.locator('[name=price]').fill('500')
    admin.locator('dialog .primary').click()
    expect(admin.locator('article')).to_have_count(33)
    admin.locator('article').last.locator('.danger').click()
    expect(admin.locator('article').last).to_contain_text('Скрыта')
    click(admin,'tab:hours')
    admin.locator('[name=opening]').select_option('540')
    admin.locator('#hours .primary').click()
    expect(admin.locator('#notice')).to_have_text('Сохранено')
    click(admin,'tab:access')
    admin.locator('input[name=uid]').fill("102")
    admin.locator('#access button').click()
    expect(admin.locator('[data-go="remove:102"]')).to_be_visible()
    q.reload()
    click(q,'admin')
    expect(q.locator('article')).to_have_count(2)
    expect(q.locator('a.call-client')).to_have_count(0)
    click(admin,'remove:102')
    expect(admin.locator('[data-go="remove:102"]')).to_have_count(0)
    click(p,'mine')
    p.locator('[data-go^="cancel:"]').click()
    p.locator('dialog .primary').click()
    expect(p.locator('.empty')).to_contain_text("пока нет")
    assert not errors, errors
    browser.close()
    server.shutdown()
    server.server_close()
    print("UI: OK (client, other, admin; search, book, busy, reschedule, manual, services, hours, access, cancel)")
