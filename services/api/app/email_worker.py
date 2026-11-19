"""Separate encrypted SMTP outbox. No email payloads or secrets are logged.
Delivery is at-least-once; SMTP acknowledgement ambiguity can duplicate a reset email.
Reset tokens themselves are one-time and expire after one hour.
"""
import json,smtplib,ssl,time,logging
from email.message import EmailMessage
from datetime import datetime,timezone,timedelta
from sqlalchemy import select,text
from .db import SessionLocal,Record,now
from .config import settings
from .brokers import encrypt,decrypt
log=logging.getLogger('hermes.email')
def deliver_once():
    if not settings.smtp_host or not settings.encryption_key:return
    with SessionLocal.begin() as db:
        if db.bind.dialect.name=='postgresql' and not db.scalar(text('SELECT pg_try_advisory_xact_lock(72193625)')):return
        jobs=db.scalars(select(Record).where(Record.kind=='email').with_for_update(skip_locked=True).limit(10))
        for job in jobs:
            body=json.loads(decrypt(job.payload))
            if body.get('next_attempt','')>now():continue
            try:
                message=EmailMessage();message['From']=settings.smtp_from;message['To']=body['to'];message['Subject']=body['subject'];message.set_content(body['body'])
                with smtplib.SMTP(settings.smtp_host,settings.smtp_port,timeout=10) as smtp:
                    smtp.starttls(context=ssl.create_default_context())
                    if settings.smtp_user:smtp.login(settings.smtp_user,settings.smtp_password)
                    smtp.send_message(message)
                job.kind='email_sent';job.payload=json.dumps({'delivered_at':now()})
            except Exception:
                attempts=body.get('attempts',0)+1
                if attempts>=5:
                    job.kind='email_failed';job.payload=json.dumps({'attempts':attempts})
                    db.add(Record(user_id=job.user_id,kind='notification',payload=json.dumps({'event':'EMAIL_DELIVERY_FAILED'})))
                    log.error('Email delivery exhausted retries')
                else:
                    body['attempts']=attempts;body['next_attempt']=(datetime.now(timezone.utc)+timedelta(seconds=min(30*2**attempts,600))).isoformat()
                    job.payload=encrypt(json.dumps(body));log.warning('Email delivery delayed')
def main():
    logging.basicConfig(level=logging.INFO)
    while True:
        try:deliver_once()
        except Exception:log.error('Email outbox transaction failed')
        time.sleep(5)
if __name__=='__main__':main()
