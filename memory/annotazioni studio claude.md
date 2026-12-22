# Annotazioni dello studio di Claude

Fotografia dello studio completo di Pastasciutta fatto il 21 dicembre 2026 da
Claude Code (Claude Opus 5.6) sul commit `4c86143` di `main`.

Questo file non sostituisce [`PRD.md`](PRD.md) per il comportamento atteso, né
[`TODO.md`](TODO.md) per le priorità. Durante lo studio non è stato modificato
codice applicativo e non c'è stato alcun accesso alla VPS o ai dati reali.

Ogni nota dice quanto è solida:

- **Provato**: riprodotto eseguendo il codice in una copia isolata, con un
  MongoDB temporaneo e dati finti;
- **Letto**: visto nel codice, non eseguito;
- **Da verificare**: dipende da qualcosa che non è stato possibile guardare, per
  esempio la situazione reale sulla VPS.

Le osservazioni di sicurezza non sono in questo file: le ha il titolare, fuori
dalla repository. Il programma di lavoro resta quello di
[`P1_SECURITY_RUNBOOK.md`](security/P1_SECURITY_RUNBOOK.md).

## 1. Stato della repository e dei test

I controlli automatici su GitHub falliscono dal 2 dicembre (`cc45288`). L'app non
c'entra: tre test di contratto non sono stati aggiornati quando sono cambiate le
API.

- `test_openapi_contract_is_unchanged`
- `test_phase3_keeps_exact_openapi_contract_and_unique_routes`
- `test_phase3_router_ownership_counts_are_stable`: le rotte del magazzino sono
  32, il test ne aspetta 31.

Finché restano rossi, la CI si ferma lì e **non esegue più test e build del
frontend**. Vanno riallineati prima di fidarsi di nuovo dei controlli automatici.

| Controllo eseguito in locale | Esito |
| --- | --- |
| Backend, `pytest backend/tests` | 322 superati, 3 falliti (quelli sopra), 36 saltati |
| Test d'integrazione isolati | 8 dei 36 saltati, eseguiti a parte: tutti superati |
| Test che richiedono un server acceso | gli altri 28: **non eseguiti** |
| Frontend, Jest | 109 superati, 2 falliti |
| Build di produzione React | riuscita |
| `scripts/check_repository_hygiene.py` | superato |

I 2 test frontend falliti (`MediaLocaliPage.test.js`) dipendono dalla versione di
Node usata in locale, la 20.16, che scrive `2.986` al posto di `2986`. Non sono
una regressione.

**Da verificare**: l'eccezione dei prodotti Gioia (`4c86143`) probabilmente non è
ancora in produzione. L'ultimo aggiornamento della VPS risulta del 14 dicembre.

## 2. Bug riprodotti

Sono tutti **provati** e ancora da correggere. Le correzioni indicate sono idee,
non decisioni prese.

### 2.1 Una richiesta merce può essere evasa due volte

- **Cosa succede**: se due dispositivi evadono la stessa richiesta nello stesso
  momento, la merce viene scalata due volte. Su 12 richieste da 5 pezzi sono
  risultate doppie tutte e 12: giacenza 880 invece di 940.
- **Dove**: `evade_richiesta`, `backend/app/routers/warehouse.py:1140`. Legge lo
  stato, scala la merce e solo alla fine (riga 1172) segna la richiesta come
  evasa, senza controllare che fosse ancora in attesa. `conferma_richiesta` (riga
  1180) ha lo stesso schema sull'ultimo passo. In
  `frontend/src/pages/MagazzinoRichiestePage.js:119` il pulsante resta attivo
  durante l'invio.
- **Idea**: prenotare prima la richiesta con un aggiornamento condizionato allo
  stato, come fa già `segnala_errore_richiesta` (riga 1236), e scalare la merce
  solo dopo.

### 2.2 Reset di mezzanotte: una comanda può sparire

- **Cosa succede**: una comanda inserita mentre il reset sta archiviando non resta
  né tra gli ordini attivi né in archivio.
- **Dove**: `_atomic_archive_and_clear` in `backend/app/tasks/maintenance.py`
  legge tutto, copia in archivio e poi esegue `delete_many({})`, che cancella
  anche ciò che è arrivato nel frattempo.
- **Idea**: cancellare soltanto i documenti effettivamente copiati.

### 2.3 Reset di mezzanotte: contatori azzerati anche se l'archivio fallisce

- **Cosa succede**: le comande vecchie restano attive, la numerazione riparte da 1
  e le prime comande nuove vengono rifiutate con errore 409. Con tre comande
  rimaste indietro, le prime tre nuove sono state rifiutate.
- **Dove**: `backend/app/tasks/midnight.py:30-40`. Il commento dice che
  l'azzeramento avviene solo se l'archivio è riuscito, ma il codice lo esegue
  sempre. È il punto R1 del TODO.

### 2.4 Reset di mezzanotte: ora sbagliata quando cambia l'ora

- **Cosa succede**: quando finisce l'ora legale il reset parte alle 23:00 e poi di
  nuovo a mezzanotte. In base al codice è già successo il 25 ottobre 2026 e
  succederà il 31 ottobre 2027. Quando l'ora legale inizia, il 28 marzo 2027,
  parte all'una.
- **Effetto**: alle 23:00 le comande attive escono dagli schermi e la numerazione
  riparte da 1. I conteggi della giornata non si perdono, perché il Report rilegge
  anche l'archivio (**letto**).
- **Dove**: `midnight_scheduler`, `backend/app/tasks/midnight.py:77-84`. La
  differenza tra due orari dello stesso fuso ignora il cambio d'ora.
- **Idea**: calcolare l'attesa in UTC, come fa già
  `backend/app/tasks/warehouse_inventory_snapshots.py:28`.

### 2.5 Cambiare un prezzo cambia i totali delle giornate chiuse

- **Cosa succede**: portando CARB da 10 a 12 €, una giornata già chiusa con 100
  paste passa da 1.000 a 1.200 € in griglia, dettaglio ed elenco dello Storico
  chiusure. Numeri e Fatturato restano correttamente a 1.000 €.
- **Dove**: `backend/app/routers/report.py:419`, `:615`, `:836` e
  `backend/app/services/report.py:606`, `:773` usano il listino di oggi
  (`_get_pasta_dict_for`) invece di quello salvato con la giornata
  (`pasta_dict_snapshot`). Anche il Report aperto su una data passata carica il
  listino di oggi: `frontend/src/pages/ReportBetaPage.js:366-378` (**letto**).
- **Contratto**: è in contrasto con il PRD, righe 397-398 e 713.
- **Idea**: usare ovunque la regola di Numeri, con il listino di oggi soltanto per
  i giorni che non ne hanno uno salvato.

### 2.6 Report: un salvataggio fallito si perde senza avviso

- **Cosa succede**: se la rete cade mentre si scrive 250 al posto di 10, dopo pochi
  secondi lo schermo torna a 10. Nessun avviso e nessun nuovo tentativo.
- **Dove**: `queueCashPatch`, `frontend/src/pages/ReportBetaPage.js:480`. La
  modifica esce dalla coda prima dell'invio e l'errore finisce solo nella console.
  `scheduleBevSave` (riga 507) ha lo stesso schema per le bevande (**letto**).
- **Idea**: rimettere in coda la modifica e riprovare. Non reintrodurre i banner di
  conflitto, che il titolare ha escluso.

### 2.7 Tablet: una comanda può non comparire

- **Cosa succede**: una comanda creata tra l'apertura della pagina e l'avvio del
  collegamento live non compare. Dopo 3 minuti era sul server ma non sul tablet;
  ricaricando la pagina si vede.
- **Dove**: `ws.onopen`, `frontend/src/contexts/OrderContext.js:212`. Al primo
  collegamento ferma la lettura periodica, ma rilegge le comande solo dopo una
  riconnessione.
- **Idea**: rileggere sempre una volta appena il collegamento è attivo.

### 2.8 Ricaricare mentre il backend riparte fa uscire l'utente

- **Cosa succede**: se al caricamento la rete manca o il server risponde 502, l'app
  cancella la sessione e torna al login.
- **Dove**: `initAuth`, `frontend/src/contexts/AuthContext.js:142`, tratta qualsiasi
  errore come sessione scaduta. `UpdateBanner` ricarica da solo le pagine entro un
  minuto da ogni nuova build, quindi durante un deploy può capitare a molti
  dispositivi insieme.
- **Idea**: chiudere la sessione solo se il backend la rifiuta davvero, e riprovare
  negli altri casi. Nel frattempo, nei deploy, riavviare il backend prima di
  pubblicare la nuova build.

### 2.9 Carico Derrate bloccato senza foto

- **Cosa succede**: la pagina dice che la foto è facoltativa, ma senza foto il
  pulsante di conferma resta spento. Il backend accetterebbe il carico (**letto**,
  `backend/app/routers/warehouse.py:1475-1479`).
- **Dove**: `frontend/src/pages/NuovoCaricoPage.js:361` non considera
  `invoiceOptional`. Lo stesso vale per i carichi di solo ragù (**letto**).

### 2.10 Cronologia movimenti: il clic su un prodotto non filtra

- **Cosa succede**: cliccando il nome di un prodotto si vedono ancora i movimenti di
  tutti i prodotti, sotto l'etichetta di quello scelto.
- **Dove**: `frontend/src/pages/CronologiaMovimentiPage.js:278`. La ricerca parte
  prima che il nuovo filtro sia attivo.

### 2.11 Rinominare un prodotto sotto zero ne azzera la giacenza

- **Cosa succede**: con un prodotto a -25, cambiare solo il nome chiede il motivo
  della forzatura e invia quantità 0.
- **Dove**: `frontend/src/pages/ProdottiMagazzinoPage.js:129` e `:176` portano a zero
  i valori negativi.

## 3. Difetti letti nel codice, non provati

- **Due dispositivi sullo stesso Report**: banconote, prezzi manuali e commenti
  vengono salvati come blocco intero (`backend/app/routers/report.py:524-534`),
  quindi vince l'ultimo che salva.
- **Magazzino bevande** (`MagazzinoBevandePage`): salva la riga intera, non aggiorna
  casse e sfuse e legge `10+5` come 10, mentre il Report legge 15. Oggi si raggiunge
  solo scrivendo l'indirizzo. Riguarda il punto 3 del TODO.
- **Storico bevande** (`StoricoBevandePage`): usa i prezzi di oggi, non quelli
  salvati con la giornata.
- **Conteggio ordini per giorno**: `_orders_aggregate_for_date`
  (`backend/app/services/report.py:740`) confronta orari italiani con orari UTC. Le
  comande tra mezzanotte e l'una, le due con l'ora legale, finiscono nel giorno
  prima. Riguarda solo `orders_total`.
- **Cronologia movimenti**: mostra al massimo 1000 righe senza dirlo, quindi i totali
  di periodi lunghi possono essere parziali.
- **Eliminare un prodotto** (`backend/app/routers/warehouse.py:570`): non registra un
  movimento e non controlla le richieste in attesa.
- **Eliminare una fattura o un versamento** lascia la foto sul disco.
- **Dizionario bevande**: se il caricamento fallisce mostra i prezzi predefiniti;
  salvando si sovrascriverebbero quelli veri.
- **Report bevande**: calcola "oggi" in UTC, quindi subito dopo mezzanotte propone
  ancora il giorno prima.
- **CSV del Report ordini**: il nome del file usa la data selezionata anche se a
  schermo ci sono ancora i dati di un'altra data.
- **Foto non compresse** in fatture, fatture globali e prodotti; chiusure, versamenti
  e carichi invece le comprimono.
- **Lavori pesanti nel processo che serve la Cassa**: Excel di Numeri, griglia
  chiusure fino a 365 giorni, scanner documenti. Tempi non misurati.
- **`backend/scripts/reset_magazzino.py`** cancella richieste e carichi e azzera le
  giacenze senza chiedere conferma.
- **`setup.sh`**, rilanciato su un server già configurato, riscrive `.env` e Nginx.
- **`backend/audit_inventario.py`** somma i carichi, che però vengono cancellati dopo
  90 giorni: segnala differenze che non esistono. La fonte giusta è
  `stock_movements`.

## 4. Documenti e codice non allineati

- **Prezzi storici**: il PRD li vuole congelati, lo Storico chiusure no (vedi 2.5).
- **PRD 6.1** descrive ancora la colonna bevande nella Cassa di Flaminio, tolta il 2
  settembre. Il ramo `test-cassa-automatica` corregge il testo.
- **`WAREHOUSE_LOAD_RETENTION_WARNING.md`** dice che la cancellazione dei carichi
  dopo 90 giorni non è ancora distribuita, ma il codice è in `main` dal 2 settembre.
  I vecchi carichi che l'avviso chiedeva di valutare prima sono probabilmente già
  stati cancellati (**da verificare**).
- **PRD 6.6 e 6.7**: il primo dice che i documenti dei carichi restano utili alle
  analisi, il secondo che si cancellano dopo 90 giorni.
- **TODO, punto 2 (R2)**: il valutatore numerico condiviso risulta da fare, ma è già
  in parte introdotto dal 18 novembre.
- **`CHANGELOG_MULTI_AGENT.md`**: il "Contesto rapido" parla di `server.py` da oltre
  5500 righe, oggi sono 278. La regola di archiviare le voci oltre le 500 righe non è
  rispettata: il file ne ha più di 1600.
- **`MEMORY_VPS_ROLLOUT_RUNBOOK.md`**, paragrafo 9: avvia `python -m memory_worker`
  senza entrare in `backend`, quindi il modulo non verrebbe trovato (**letto**).
- **Python**: CI e documenti locali usano la 3.12, la VPS la 3.10.
- **Build**: alcuni documenti dicono `yarn build`, il deploy usa `npm run build`.
- **Sigla `BP`**: per il PRD è Buoni Pasto, in `ChiusureExcelPage.js:36` il
  suggerimento dice "Banca Popolare".

## 5. Lavori aperti

Per l'ordine vale il [`TODO.md`](TODO.md). In più:

- **Memoria operativa**: fasi 0-6 pronte e provate in locale, non installata sulla
  VPS, non raccoglie nulla. Serve prima l'autenticazione MongoDB (fase 3 del piano
  P1). C'è un problema di capacità non previsto nei runbook (**letto**): con i valori
  predefiniti rilegge l'archivio a 50 comande al minuto, al massimo 72.000 al giorno.
  Ipotizzando 2.500 comande al giorno, dopo circa un mese un giro completo dura più
  di un giorno, e finché il giro non è completo la fotografia giornaliera resta
  `partial` (`backend/memory_worker/sources/orders.py:376`,
  `backend/memory_worker/snapshots.py:109`). Va risolto prima dell'attivazione.
- **Ramo `test-cassa-automatica`** (`4846d60`), da non unire ancora: quando il numero
  sta prima della lettera, la lettera diventa una bevanda (**provato**).

| Scritto in Cassa | In cucina | Bevande registrate |
| --- | --- | --- |
| `CARB 12 C` | `CARB` | 12 Coca-Cola |
| `CARB 7 F` | `CARB` | 7 Fanta |
| `CARB 4 S` | `CARB` | 4 Sprite |
| `CARB NO PEPE 9 F` | `CARB NO PEPE` | 9 Fanta |
| `CARB C 12` | `CARB C 12` | nessuna |

Unendolo a `main` il conflitto è solo nel changelog e i test falliti restano gli
stessi tre della sezione 1. Il frontend del ramo non è stato letto.

## 6. Pagina Annotazioni paste

### 6.0 Avanzamento al 22/12/2026

Il titolare ha approvato il lavoro in due passi, entrambi fatti nel codice.

1. **Vocabolario** (21/12). Sulle frasi reali ricorrenti le note capite per intero
   passano dall'83,7% al 93,7%.
2. **Pagina con i numeri** (22/12). Schede Numeri, Insegna le sigle e Dettaglio,
   tutte basate su conteggi preparati di notte. Il titolare ha chiesto di poterla
   aprire durante il servizio e ha tolto "Cliente da solo" dal confronto tra locali.

Misure su 504.348 ordini finti costruiti con le frasi reali (**provato** in locale):

| Azione | Durata | Attesa mediana della Cassa |
| --- | --- | --- |
| Pagina chiusa | - | 4 ms |
| Numeri, 30 giorni | 0,4 s | 6 ms |
| Dettaglio, 30 giorni | 0,2 s | 10 ms |
| Dettaglio, 182 giorni | 0,7 s | 9 ms, un picco di 103 ms |
| Preparazione di 182 giorni senza pause | 36 s | 7 ms |

La vecchia analisi impiegava 6,7 s su 75.000 ordini e portava la Cassa a 188 ms.

`BIC` accompagna quasi sempre parmigiano o pecorino (2.170 volte su 2.176 nelle
frasi ricorrenti): quelle paste sono gia contate tra le aggiunte. Restano aperti:
significato di `TEL` e `T`; `S/PEPE` ancora letto come cliente da solo; proposta di
gruppi di parole simili; esportazione Excel; parole insegnate non raccolte dalla
Memoria operativa. I paragrafi 6.1, 6.2 e 6.4 descrivono la situazione precedente.

### 6.1 Come funziona oggi

- `GET /lab/pasta-annotations` (`backend/app/routers/laboratory.py:133`) legge tutte
  le comande del periodo, massimo 366 giorni, e le interpreta da capo a ogni
  richiesta. Può girare una sola analisi alla volta.
- Le regole di lettura sono in `backend/annotation_semantics.py`, usato anche dalla
  Memoria operativa. Somiglianze e decisioni sono in
  `backend/app/services/pasta_annotation_learning.py`.
- `frontend/src/pages/PastaAnnotationsLabPage.js` ha cinque viste, tutte a tabella, e
  si apre su "Da confermare".

### 6.2 Perché le sigle uguali non vengono riunite

1. Si può insegnare solo la parola che segue NO, SENZA, POCO, PIÙ o un'allergia. Ciò
   che finisce in "Da interpretare" si può guardare, ma non spiegare al sistema.
2. Dopo NO e SENZA viene letta una sola parola, anche se è un articolo.
3. Una `S` isolata vuol dire sempre "cliente da solo", anche in `S/PEPE`.
4. `+` e `-` vengono ignorati.
5. "Frasi complete" separa ogni modo di scrivere: la stessa richiesta scritta in
   cinque modi occupa cinque righe.
6. Le paste scritte in modo diverso dal listino sono escluse e la pagina non lo dice.
7. Vengono proposte al massimo 20 coppie, una per volta, e ogni conferma ricalcola
   tutto il periodo.
8. Non ci sono grafici, andamenti, confronti o esportazioni.

Esempi eseguiti sul codice attuale (**provato**):

| Scritto in Cassa | Letto oggi | Lettura attesa |
| --- | --- | --- |
| `CARB SENZA IL PEPE` | "Senza IL" | Senza pepe |
| `CARB SENZA L'UOVO` | "Senza L" | Senza uovo |
| `CARB S/PEPE` | Cliente da solo | Senza pepe |
| `CARB S GLUTINE` | Cliente da solo | Senza glutine |
| `CARB NO PEPE E FORMAGGIO` | solo Senza pepe | Senza pepe e senza formaggio |
| `CARB ASP`, `CARB T.A.`, `CARB DA PORTARE VIA` | sconosciuto | Da asporto |
| `CARB DA SOLO`, `CARB FUORI`, `CARB CIOTOLA` | sconosciuto | come `S`, `F`, `C` |
| `CARB + GUANC` | sconosciuto | Più guanciale |
| `CARB COTTA BENE` | sconosciuto | Ben cotta |
| `CARBO`, `CARBONARA`, `XL CARB` | esclusa dalle statistiche | da decidere |

Funzionano già: `NO PEPE`, `SENZA PEPE`, `ASPORTO`, `PIU GUANC`, `BEN COTTA`,
`POCO SALE`, `SENZA GLUTINE`.

### 6.3 Quanto pesa sull'app

Misure **provate** con 75.000 comande finte su 30 giorni e 6 locali, su un PC:

- l'analisi dura 6,7 secondi e la risposta pesa 4,1 MB;
- intanto una richiesta della Cassa passa da 3 a 188 millisecondi di mediana, con
  punte di 589;
- con conteggi giornalieri già pronti le stesse statistiche si leggono in 0,1
  secondi. Prepararli costa circa 50 millisecondi per giornata.

### 6.4 Proposta, da decidere con il titolare

1. **Leggere meglio**: articoli, elenchi con "E", `S/`, `+`, `-`, sigle puntate come
   `T.A.`, lettere singole valide solo se isolate.
2. **Vocabolario gestito da Simone**: qualsiasi parola può ricevere un significato,
   raccolto in famiglie (servizio, cottura, togliere, aggiungere, allergie). Il
   sistema propone gruppi di parole simili ordinati per numero di comande; Simone
   conferma il gruppo in una volta e può sempre annullare.
3. **Statistiche in prima pagina**: richieste più frequenti, andamento, incrocio tra
   paste e richieste, ore, locali, confronto con il periodo precedente ed Excel.
   L'insegnamento passa in una seconda scheda. `recharts` è già tra le dipendenze.
4. **Conteggi preparati di notte**, così la pagina non rallenta più la Cassa.

### 6.5 Vincoli da rispettare

- Il riconoscimento rigido usato da Report e Analisi non si tocca: un vocabolario più
  largo vale solo in questa pagina.
- La somiglianza tra parole propone, non unisce mai da sola.
- Il testo originale delle comande resta sempre visibile e non viene modificato.
- Ogni decisione si può annullare e vale anche per il passato.
- `T` da sola resta sconosciuta finché il titolare non ne chiarisce il significato.
- Se cambia `annotation_semantics.py` va aumentata la versione delle regole e va
  controllata la Memoria operativa, che usa lo stesso modulo.
- La pagina resta riservata a Simone.

### 6.6 Domande aperte

- Quale numero deve vedersi per primo aprendo la pagina?
- Le paste scritte male, come `CARBO`, si contano in questa pagina?
- Che cosa significa `T` da sola?
- `C`, `S` e `F` oggi indicano ciotola, cliente da solo e tavoli fuori; nel ramo
  `test-cassa-automatica` diventano anche Coca-Cola, Sprite e Fanta. Va chiarito
  prima di unire il ramo.

## 7. Che cosa non è stato verificato

- La produzione: configurazione, dati e versione installata sulla VPS.
- Le annotazioni vere: esempi e misure della sezione 6 sono costruiti, quindi i
  numeri reali saranno diversi.
- I 28 test che richiedono un server acceso, tra cui login e ordini, isolamento dei
  locali, carichi e richieste merce.
- Alcune parti non lette per intero: `memory_worker/stores/mongo.py` dopo la riga
  330, `memory_worker/sources/report.py` e `warehouse.py`,
  `test_pasta_annotation_learning.py`, alcuni script di manutenzione, i file Docker e
  gli esempi in `deploy/`.
