"""SMS through HotSMS. sms.queue() writes a QUEUED row; sms.send_due() sends what is due on a background thread
(sms.outbox)."""


def queue(*args, **kwargs):
    from sms import outbox
    return outbox.queue(*args, **kwargs)


def send_due():
    from sms import outbox
    return outbox.send_due()
