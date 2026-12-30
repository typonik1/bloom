import os
import hashlib
import sys
import threading
from pathlib import Path

if Path(__file__).with_name(".deps").exists():
    sys.path.insert(0, str(Path(__file__).with_name(".deps")))

from dotenv import load_dotenv
from waitress import serve
from app import App, max_request
import mailing
from storage import Local, Postgres


def mailing_worker(app):
    while True:
        app.mail_changed.clear()
        try:
            if mailing.deliver(app, max_request):
                app.mail_changed.wait(0.25)
                continue
        except Exception as e:
            print("Ошибка очереди рассылок:", type(e).__name__, flush=True)
        app.mail_changed.wait(30)


def scheduler(app):
    while True:
        app.new_booking.clear()
        try:
            app.flush_clients()
            app.flush_alerts()
            app.tick()
        except Exception as e:
            print("Ошибка планировщика:", type(e).__name__, flush=True)
        app.new_booking.wait(60)


if __name__ == "__main__":
    load_dotenv(Path(__file__).with_name(".env"), interpolate=False)
    demo = "--demo" in sys.argv
    if not demo and os.getenv("DATABASE_URL"):
        store = Postgres(os.environ["DATABASE_URL"])
    elif not demo and os.getenv("REQUIRE_POSTGRES") == "1":
        sys.exit("Не подключена база Postgres")
    else:
        path = Path("demo.sqlite" if demo else os.getenv("DB_PATH",".data/bloom.sqlite"))
        path.parent.mkdir(parents=True,exist_ok=True)
        store = Local(path)
    app = App(store, os.environ, demo)
    if not demo and os.getenv("ADMIN_MODE") == "owners":
        if len(app.owners) not in (2,4) or len(app.owners) != len(os.environ.get("OWNER_ID","").split(",")):
            sys.exit("Нужны два или четыре разных ID владельцев MAX")
        revision = hashlib.sha256(",".join(sorted(app.owners)).encode()).hexdigest()[:16]
        print(f"BLOOM owners: count={len(app.owners)} revision={revision}",flush=True)
    if "--subscribe" in sys.argv or (not demo and os.getenv("SUBSCRIBE_ON_START") == "1"):
        if not app.ready:
            sys.exit("Заполните BOT_TOKEN, BOT_USERNAME, WEBHOOK_SECRET и PUBLIC_URL")
        reply = max_request(app.token, "/subscriptions", dict(url=app.base+"/max",
                            update_types=["bot_started","message_created"], secret=app.secret))
        if not reply.get("success"):
            sys.exit("MAX не подтвердил подписку")
        print("MAX: подписка подтверждена", flush=True)
        if "--subscribe" in sys.argv:
            sys.exit(0)
    if app.ready:
        threading.Thread(target=scheduler,args=(app,),daemon=True).start()
        if not app.owner_only:
            threading.Thread(target=mailing_worker,args=(app,),daemon=True).start()
    host = "127.0.0.1" if demo else "0.0.0.0"
    port = int(os.getenv("DEMO_PORT","8765") if demo else os.getenv("SERVER_PORT") or os.getenv("PORT","8000"))
    print(f"BLOOM {'demo' if demo else 'MAX' if app.ready else 'setup'}: http://{host}:{port}", flush=True)
    serve(app, host=host,port=port, max_request_body_size=1048576, threads=6)
