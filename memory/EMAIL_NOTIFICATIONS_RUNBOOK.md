# Notifiche email per errori di ricezione merce

Il backend accoda una mail quando un locale conclude il controllo di una
richiesta evasa con `Segnala errore`. Il destinatario predefinito è
`info@pastasciuttaroma.it`.

## Configurazione VPS

Aggiungere a `/opt/pastasciutta/backend/.env` i parametri Aruba Business della
casella mittente. Non inserire mai password SMTP nel repository o nel frontend.

```env
GOODS_RECEIPT_ERROR_EMAIL_TO=info@pastasciuttaroma.it
SMTP_HOST=out.postassl.it
SMTP_PORT=465
SMTP_USERNAME=info@pastasciuttaroma.it
SMTP_PASSWORD=<password della casella, solo sulla VPS>
SMTP_FROM_EMAIL=info@pastasciuttaroma.it
SMTP_FROM_NAME=Pastasciutta Roma
SMTP_USE_SSL=true
SMTP_STARTTLS=false
```

Dopo la modifica riavviare soltanto il backend:

```bash
sudo systemctl restart pastasciutta-backend
sudo systemctl status pastasciutta-backend --no-pager
```

## Comportamento e diagnosi

La segnalazione viene prima salvata nella collection MongoDB
`email_notification_outbox`; il cassiere non aspetta la connessione SMTP.
Il worker prova l'invio in background e, in caso di errore, conserva la mail e
la ritenta con intervalli crescenti fino a un massimo di un'ora tra i tentativi.

Gli stati previsti sono `pending`, `sending`, `retry`, `sent` e `cancelled`.
Una voce rimasta in `sending` per più di dieci minuti viene recuperata
automaticamente. Una notifica orfana, per la quale la richiesta non risulta
effettivamente in stato `errore`, viene annullata senza essere inviata.

Per verificare gli ultimi invii senza mostrare la password SMTP:

```bash
mongosh pastasciutta --quiet --eval '
db.email_notification_outbox.find(
  {},
  {_id:0,id:1,status:1,to:1,request_id:1,attempts:1,created_at:1,sent_at:1,last_error:1}
).sort({created_at:-1}).limit(20).forEach(printjson)'
```

Per controllare i log del worker:

```bash
sudo journalctl -u pastasciutta-backend --since "30 minutes ago" --no-pager \
  | grep EMAIL_OUTBOX
```

## Rollback

Il rollback del codice non altera le richieste merce. Le notifiche già presenti
nella outbox restano nel database ma non vengono processate finché non viene
ridistribuita una versione che contiene il worker. Non eliminare la collection
se ci sono elementi `pending` o `retry` da consegnare.
