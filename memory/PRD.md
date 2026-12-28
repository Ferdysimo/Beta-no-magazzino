# PRD - Pastasciutta Roma

Stato: contratto funzionale corrente

Ultimo allineamento: 2 ottobre 2026

## 1. Scopo del documento

Questo PRD descrive che cosa deve fare oggi l'applicazione Pastasciutta Roma,
quali comportamenti non devono regredire e quali limiti sono ancora aperti.
Serve come punto di orientamento per il titolare, gli sviluppatori e gli agenti
Codex che lavorano sul repository da postazioni diverse.

Il PRD non e:

- un changelog;
- una raccolta di idee future;
- un runbook di produzione;
- un contenitore di password, token, chiavi, indirizzi IP o credenziali.

In caso di conflitto:

1. una decisione esplicita e recente del titolare ha la precedenza;
2. questo PRD definisce il comportamento atteso;
3. test e codice mostrano il comportamento implementato;
4. una differenza tra PRD e implementazione deve essere trattata come bug o
   decisione da chiarire, non corretta silenziosamente nel documento;
5. il changelog spiega come e perche il sistema e arrivato allo stato corrente.

## 2. Visione del prodotto

Pastasciutta Roma e un'applicazione interna multi-locale che coordina il lavoro
quotidiano dei ristoranti e del magazzino centrale. Deve permettere di:

- creare e seguire gli ordini di pasta in tempo reale;
- coordinare Cassa, Tablet Generale, Bollitori e Monitor Clienti;
- compilare il Report giornaliero di ogni locale;
- conservare uno storico affidabile di paste, cassa e bevande;
- produrre Excel utilizzabili per Numeri e Analisi mensile;
- gestire richieste merce, DDT, carichi, inventario e movimenti di stock;
- gestire documenti operativi e relativi allegati;
- controllare versione, dispositivi online ed errori applicativi;
- aggiungere nuovi locali senza introdurre logica duplicata per ciascuna sede.

L'app non e un servizio pubblico e non prevede registrazione autonoma degli
utenti. E uno strumento operativo: continuita, isolamento dei locali e
correttezza dei dati hanno priorita sulle funzioni decorative.

## 3. Principi vincolanti

1. **Isolamento dei locali**: un locale vede e modifica soltanto i propri dati.
2. **Backend autoritativo**: ruoli, tenant e operazioni sensibili sono validati
   dal backend; nascondere un pulsante nel frontend non e sicurezza.
3. **Continuita operativa**: un aggiornamento del codice non deve azzerare dati
   MongoDB o upload persistenti.
4. **Storico spiegabile**: cancellazione, correzione manuale e riporto automatico
   devono avere semantiche distinguibili.
5. **Giornata italiana**: i confini giornalieri usano sempre `Europe/Rome`,
   inclusi cambio ora, mezzanotte, storico ed export.
6. **Compatibilita dei dati**: le nuove versioni devono continuare a leggere i
   documenti storici supportati o segnalare esplicitamente cio che manca.
7. **Fallimento isolato**: diagnostica, export o future funzioni analitiche non
   devono trascinare con se gli ordini e il lavoro quotidiano.
8. **Nessuna scorciatoia nascosta**: backdoor, kill switch invisibili e bypass
   permanenti non fanno parte del prodotto.

## 4. Architettura corrente

### 4.1 Componenti

- Frontend React, attualmente basato su Create React App/Craco.
- Backend FastAPI in Python.
- MongoDB come database operativo.
- WebSocket come canale real-time principale, con rilettura periodica di controllo.
- File allegati nel filesystem configurato da `UPLOADS_DIR`, fuori dal
  repository in produzione.
- Nginx davanti all'applicazione sulla VPS.

Il backend e stato separato per dominio:

```text
backend/app/core       configurazione, sicurezza, database, tempo, file
backend/app/schemas    contratti dati
backend/app/services   logica di dominio
backend/app/routers    API HTTP e WebSocket
backend/app/tasks      mezzanotte, recovery e manutenzione
backend/app/bootstrap  composizione FastAPI e lifecycle
backend/server.py      entrypoint e compatibilita con import storici
```

Nuova logica di dominio non deve essere aggiunta a `server.py`.

### 4.2 Ambienti

L'ambiente locale di riferimento usa:

- Python 3.12;
- Node.js 20;
- Yarn 1.22.22;
- MongoDB 8.0.

Sono supportati l'avvio Docker descritto in `LOCAL_DOCKER.md` e l'avvio nativo
Windows descritto in `LOCAL_NATIVE.md`. Il database locale deve restare separato
da quello di produzione.

La produzione gira su VPS Ubuntu. HTTPS e attivo; redirect HTTP, firewall,
rotazione completa dei segreti e gli altri controlli infrastrutturali P0 devono
essere verificati durante il rollout P0-B, non dati per acquisiti.

## 5. Identita, ruoli e tenant

### 5.1 Matrice funzionale

| Attore | Ambito | Capacita principali | Esclusioni principali |
|---|---|---|---|
| Anonimo | Nessun tenant | Login, endpoint tecnici pubblici minimi, apertura di un upload solo con URL firmato valido | Tutti i dati operativi |
| Locale (`restaurant`) | Solo il proprio locale | Ordini, tablet, Report del giorno, documenti del locale, richieste merce e conferma ricezione | Impersonazione, configurazioni globali, dati di altri locali |
| Magazziniere (`magazzino`) | Magazzino centrale | Evasione richieste, carichi, DDT, consultazione prodotti, stock e movimenti necessari al flusso operativo | Creazione/modifica/cancellazione catalogo prodotti e fornitori, forzatura quantita |
| Federico (`supervisor`) | Locale selezionato | Selezione locale, Report e storico, Numeri, storico chiusure, audit Cassa, diagnostica, controllo caricamenti chiusure, notifiche sulle chiusure mancanti, controllo versamenti e arrotondamenti, dizionario paste e listino bevande secondo le route abilitate | Magazzino globale, Analisi mensile completa, documenti globali, creazione locali e mutazioni globali |
| Admin (`admin`) | Globale o locale selezionato | Amministrazione operativa, impersonazione, mutazioni globali, export e correzioni autorizzate | Creazione nuovi locali riservata a Simone |
| Simone (`admin`) | Globale o locale selezionato | Tutte le capacita Admin, controllo caricamenti chiusure e creazione/configurazione iniziale di nuovi locali | Nessun bypass fuori dalle route autorizzate |

La matrice e un contratto di prodotto, ma ogni route deve applicarlo nel backend.
Ogni nuova route deve dichiarare e testare esplicitamente l'accesso per:
anonimo, locale, magazzino, Federico, Admin e Simone.

### 5.2 Sessione e selezione locale

- L'identita autenticata e trasportata in un JWT firmato.
- Token e locale selezionato sono conservati in `sessionStorage`, quindi sono
  isolati per scheda del browser.
- Admin e Federico mantengono la propria identita privilegiata mentre scelgono
  il tenant effettivo su cui lavorare.
- Il tenant effettivo viene comunicato al backend tramite header dedicati solo
  per ruoli autorizzati; un locale normale non puo sovrascriverlo.
- Nel Report live, Admin e Federico devono indicare un locale operativo valido:
  il backend non puo mai usare come proprietario dei dati il loro account
  tecnico. Corpo e header devono concordare; un autosalvataggio gia accodato
  conserva il locale selezionato al momento della modifica e viene rifiutato se
  il contesto cambia in modo incoerente.
- Soltanto l'account tecnico `Admin` mostra nell'intestazione del Report il
  `Fatturato` live, calcolato come vendita piatti piu vendita bevande. Il ruolo
  admin di Simone non abilita questa voce; gli altri utenti continuano a vedere
  i singoli totali gia presenti nel Report.
- Aprire due schede su locali diversi non deve causare scritture incrociate.
- Gli account non vengono creati o resettati automaticamente all'avvio.
- Gli account privilegiati si gestiscono con il comando offline
  `backend/scripts/manage_account.py`.
- La Home globale di Simone mantiene direttamente la selezione locali,
  Diagnostica live e Fatture globali; gli strumenti secondari sono raccolti in
  tre hub Simone-only: `Controlli magazzino` (snapshot 06:00, audit richieste,
  trasporti), `Audit sistema` (caricamenti chiusure, ordini nascosti) e
  `Impostazioni amministrative` (creazione locali, Laboratorio).
- La Home globale di Federico mantiene la selezione locali, `Numeri` e
  `Report spicci globale`; gli altri strumenti sono raccolti in due hub
  Federico-only: `Controlli` (notifiche, caricamenti chiusure, singoli movimenti e storico
  chiusure) e `Impostazioni prezzi` (listini di bevande e paste). La Diagnostica
  live non viene mostrata nell'account Federico.
- La revoca mirata dell'account `Admin` e attiva in produzione dal 6 agosto
  2026: account e `ADMIN_MIN_TOKEN_VERSION` sono alla versione `6`. La soglia
  non deve essere abbassata.
- Cambiare la password di un account scollega tutti i suoi dispositivi: a ogni
  richiesta il backend confronta la versione della sessione con quella salvata
  nell'account. Gli altri account continuano a lavorare. Se il database non
  risponde la richiesta fallisce, ma nessuno viene scollegato.
- Una pagina gia aperta torna al login entro circa 15 secondi, alla prima
  rilettura degli ordini; nuove connessioni e nuove richieste sono rifiutate.
- Il logout ordinario resta limitato alla scheda e non revoca il JWT. Non esiste
  ancora un comando per scollegare un account senza cambiarne la password.

## 6. Flussi funzionali

### 6.1 Ordini e tablet

La Cassa crea, modifica, stampa e cancella ordini. Ogni ordine appartiene a un
solo locale.

Contratti:

- il numero ordine automatico e progressivo per locale e giornata;
- l'allocazione automatica e concorrenza-safe;
- un numero manuale puo riposizionare il contatore in avanti o indietro;
- un numero manuale gia presente tra gli ordini attivi viene rifiutato;
- l'indice univoco `(restaurant_id, order_number)` protegge gli ordini attivi;
- una cancellazione non riduce da sola il contatore;
- Tablet Generale nasconde un ordine dalla propria vista senza cancellarlo;
- la cancellazione reale dalla Cassa rimuove l'ordine operativo e crea il log
  necessario all'audit;
- un ordine cancellato non conta in Numeri o Analisi;
- un ordine completato o archiviato continua a far parte dello storico valido;
- Bollitore 1 e 2 gestiscono timer e completamento cucina;
- esclusivamente nel locale Flaminio, la Cassa espone la modalita giornaliera
  `Divisioni`: quando e attiva, il backend aggiunge automaticamente il trattino
  finale alle nuove comande la cui prima sigla appartiene all'elenco del
  Bollitore 2 (sinistra), mentre rimuove il marcatore dalle altre e le lascia al
  bollitore standard;
- i due elenchi sono configurabili dalla Cassa tramite editor a tag: si scrive
  una sigla e si preme Invio per aggiungerla, mentre la `x` del tag la elimina;
  ciascun tag puo contenere piu parole (per esempio `XL CARB`) e viene
  confrontato con l'inizio completo della descrizione; le sigle non possono
  comparire in entrambi
  i bollitori e quelle non elencate vengono comunque inviate allo standard;
  il Bollitore 2 parte da `CARB`, `PESTO`, `POM`, `AMAT`; le modifiche riguardano
  le modifiche alla configurazione riguardano soltanto le comande successive;
  se invece la descrizione di una comanda gia inviata viene corretta dalla
  Cassa, il backend ricalcola immediatamente il bollitore dalla nuova pasta;
- il pulsante `Divisioni` e condiviso tra le Casse dello stesso locale, viene
  applicato in modo autoritativo dal backend e torna automaticamente spento al
  cambio della giornata di Roma; negli altri locali il comando non viene
  mostrato e le API di configurazione rifiutano letture e modifiche;
- Monitor Clienti mostra gli ordini pronti soltanto nei locali configurati.

WebSocket notifica le variazioni al tenant corretto. Ogni pagina rilegge inoltre
la lista appena si collega e poi ogni 15 secondi, anche a collegamento attivo:
un ordine creato mentre la pagina si apre, o un messaggio perso, ricompare da solo.
La rilettura non ridisegna nulla se non ci sono differenze, non riporta gli ordini
cancellati, non tocca i timer e conserva gli ordini oltre i 500 restituiti da
`GET /api/orders`.

Nella Cassa desktop di Flaminio una colonna fissa a destra mostra tutte le
bevande del catalogo effettivo, con nome, sigla e contatore giornaliero. Il
pulsante verde `+` registra una vendita, mentre il pulsante rosso `-` storna
l'ultima vendita della stessa sigla senza permettere valori negativi. Queste
azioni usano il flusso `beverage_sales` gia esistente e aggiornano la relativa
giacenza; non modificano direttamente le righe del Report giornaliero.

### 6.2 Chiusura della giornata

Alla mezzanotte di Roma il backend:

1. congela il testo paste e il dizionario/prezzi del giorno appena chiuso quando
   i dati lo consentono;
2. copia ordini e log giornalieri nelle collection di archivio e cancella le
   sorgenti solo dopo aver verificato la copia;
3. azzera i contatori giornalieri dei locali;
4. materializza i valori di apertura del nuovo Report;
5. notifica il reset ai client connessi;
6. esegue la manutenzione degli upload in modalita best effort.

Se il backend era spento a mezzanotte, il recovery di avvio archivia gli ordini
stale prima che contaminino la nuova giornata, ricalcola i contatori e genera un
avviso amministrativo.

### 6.3 Report giornaliero

Il Report combina:

- paste del giorno;
- movimenti di cassa e canali di pagamento;
- spicci, tubetti e cassetto;
- magazzino bevande mattina/sera, ingressi e scarti;
- prezzi automatici da dizionario e prezzi manuali per righe non riconosciute;
- storico e audit delle correzioni.

Contratti:

- il testo paste automatico deriva dagli ordini validi del locale;
- le cancellazioni reali sono escluse;
- una forzatura manuale del testo paste resta protetta dagli aggiornamenti live
  finche un utente autorizzato non la sblocca;
- il salvataggio e parziale: un autosave non deve sovrascrivere campi modificati
  da un'altra scheda;
- il polling aggiorna gli altri client senza cancellare un input in modifica;
- i campi numerici non accettano testo arbitrario; le formule sono ammesse solo
  dove previste;
- il Report storico usa la data e il locale richiesti, non il polling live;
- quando il Report storico e in sola lettura, il pannello paste resta
  consultabile: si possono scorrere sia il testo incollato sia l'elenco dei
  prezzi delle righe non riconosciute, anche nella vista ingrandita, ma testo,
  prezzi e blocco degli aggiornamenti restano non modificabili e non generano
  autosalvataggi. Tutte le lenti delle caselle del riepilogo Cassa restano
  cliccabili per
  mostrare l'espressione originale e il risultato senza abilitare scritture;
- le correzioni storiche autorizzate devono restare riconoscibili nell'audit.
- l'audit Cassa mostra l'autore reale (`Federico` resta distinto da `Admin`) e
  si apre su tutti i locali, cosi anche un eventuale dato salvato fuori tenant
  resta immediatamente visibile e filtrabile.

Lo Storico chiusure mantiene la griglia sintetica, ma le celle che derivano da
un input del Report sono ispezionabili con doppio clic. Il dettaglio mostra il
risultato calcolato, l'espressione aritmetica originale e l'eventuale commento
finale inserito con il tasto destro. Sono coperti i movimenti finanziari, gli
spicci aperti e i campi Report delle bevande; i totali puramente derivati
restano riepiloghi. La funzione usa i valori grezzi e i commenti gia conservati
in `cash_daily_counts` e `beverage_daily_counts`, quindi e retroattiva quando
questi dati storici esistono e non tenta ricostruzioni quando mancano.
Il gruppo `Spicci` mostra direttamente quattro colonne separate per i rotolini
aperti da `5 €`, `2 €`, `1 €` e `0,50 €`. Ogni valore resta ispezionabile per
formula e commento, ma non serve piu aprire il dettaglio per conoscere il
taglio utilizzato.
Nei gruppi bevande, `SCARTI` precede visivamente `INGRESSI / USCITE`, seguito da
`MAGAZZINO SERA` e `VENDITE`; l'ordine non modifica calcoli o dati salvati.
La barra nera `TOTALE` in fondo alla griglia mantiene l'allineamento di tutte le
colonne, ma mostra valori aggregati soltanto per `Arr.`, `Altro` e per le
colonne del gruppo `SCARTI`; tutte le altre celle del totale restano vuote.

Nella stessa griglia, lo sfondo della cella `Arr.` e verde chiaro quando il
valore e compreso nell'intervallo inclusivo da `-5` a `+5`; per qualunque valore
esterno e rosso. Il colore riguarda soltanto lo sfondo e non altera il numero,
i calcoli o la posizione della colonna.

La cella `Altro` confronta invece i valori numerici presenti nell'espressione
grezza con i commenti inseriti per quel campo, dove ogni commento e separato dal
successivo tramite virgola. Se i conteggi non coincidono, oppure un segmento di
commento e vuoto, la cella diventa rossa nello Storico chiusure. Le virgole
decimali dell'espressione (per esempio `10,50+3,20`) restano parte dei numeri e
non aumentano il conteggio dei valori. Campo e commento entrambi vuoti sono uno
stato valido; il controllo e solo visivo e non modifica dati o calcoli.

Riporti automatici:

- `cash mattina` del nuovo giorno deriva dal `cash sera` del giorno precedente;
- il magazzino bevande mattina deriva dal magazzino sera precedente;
- il cassetto spicci del nuovo giorno deriva dal residuo precedente, al netto
  degli spicci aperti/portati;
- una correzione del giorno precedente aggiorna il riporto automatico;
- una forzatura manuale esplicita di `mattina` non deve essere sovrascritta dal
  successivo ricalcolo automatico.

Il riconoscimento automatico delle paste richiede una sigla completa: caratteri
alfabetici, numerici, underscore o segni diacritici immediatamente successivi
alla sigla la rendono non riconosciuta. Per esempio `CARBà` non è `CARB` e deve
ricevere un prezzo manuale; `CARB - asporto` resta invece una sigla valida.

Per ciascuna bevanda, la vendita calcolata usa:

```text
(sera == 0 ? 0 : mattina + ingressi - sera) - scarti
```

Il significato di `sera = 0` resta una limitazione nota: oggi viene interpretato
come dato non chiuso, non come vendita completa di tutto lo stock.

I nomi e le sigle delle bevande restano un catalogo tecnico fisso, perché le
sigle identificano anche le righe di magazzino. Federico, Admin e Simone possono
personalizzare soltanto il prezzo per ciascun locale. Ogni riga giornaliera
conserva uno snapshot del prezzo: un cambio di listino non deve ricalcolare una
chiusura già iniziata né il suo riporto cassa al giorno successivo.

### 6.4 Numeri e fatturato

La pagina Numeri dispone di due modalita selezionabili senza cambiare pagina:

- `Numeri` mostra per giorno le paste prodotte dai locali e le relative medie;
- `Fatturato` mostra, per gli stessi giorni e locali, la somma di vendita
  piatti e vendita bevande del Report e sostituisce la riga superiore con la
  media del fatturato. Giorni privi di Report restano vuoti e non abbassano la
  media.

Il fatturato usa prezzi manuali e snapshot storici dei listini paste e bevande:
una modifica successiva dei prezzi non deve cambiare i giorni gia registrati.
Non include cassa, POS, spicci, arrotondamenti o altri movimenti finanziari del
Report. L'Excel Numeri resta associato alla modalita `Numeri`:

- copre dal 1 gennaio al 31 dicembre dell'anno scelto;
- crea una colonna per ogni locale attivo;
- calcola il totale giornaliero;
- scrive le medie del mese soltanto sulla riga dell'ultimo giorno del mese;
- usa gli ordini validi attivi e archiviati, escludendo quelli cancellati;
- deduplica eventuali copie tecniche dello stesso ordine.

Federico, Admin e Simone possono accedere secondo i permessi backend correnti.

### 6.5 Analisi mensile

La pagina Analisi mensile e volutamente essenziale: selezione anno e download
dell'Excel. Il workbook generato contiene:

- un foglio per ogni locale attivo;
- un foglio `Totali` equivalente all'export Numeri;
- una riga per giorno;
- sezioni paste, movimenti finanziari, bevande e cash coerenti con il modello
  approvato;
- righe di totale mensile per separare e sommare i mesi.

Nella sezione cash, il campo `sat` del Report e Satispay e viene esportato con
l'intestazione `SAT`; non deve essere etichettato come buono pasto elettronico.
La colonna `Buoni Pasto` corrisponde invece al distinto campo `bp`.

La vecchia colonna `Spicci aperti / portati` non viene esportata: i campi
elementari degli spicci restano invariati e continuano a partecipare ai calcoli
previsti dal modello.

Nei fogli dei locali, le celle provenienti dai campi numerici del Report
conservano l'espressione aritmetica originale come formula Excel. Se, per
esempio, `FT` e stato compilato con `500+300-20`, la cella mostra il risultato
ma mantiene `=500+300-20` nella barra delle formule. Le celle calcolate di
bevande, incassi e cash espongono formule coerenti con le stesse regole del
Report. Le espressioni vengono esportate soltanto dopo la validazione della
whitelist aritmetica gia usata dall'applicazione.

Gli eventuali commenti inseriti dai cassieri con il tasto destro nel Report
diventano note contestuali sulla cella corrispondente: selezionando la cella
Excel mostra il testo, che resta inoltre leggibile per intero nella barra della
formula senza usare i commenti XML che alcune versioni di Excel rimuovono in
fase di compatibilita. La funzione e retroattiva sui dati conservati: usa il
commento finale e l'espressione grezza presenti in
`cash_daily_counts` e `beverage_daily_counts`. Se storicamente era stato
digitato soltanto il totale, il sistema conserva quel numero senza inventare
operazioni mancanti.

Le paste sono classificate tramite il dizionario del locale. Per ogni giorno il
sistema usa, in ordine:

1. snapshot del dizionario/prezzi salvato per quella giornata;
2. dizionario corrente come fallback soltanto per giorni storici senza snapshot.

Le colonne analitiche seguono il modello approvato per il locale: Flaminio usa
il profilo esteso con `Carzuc` e `Amatriciana` separate; Corso Vittorio usa il
profilo standard con `Amatriciana` separata; Grazie, Brazzà e i nuovi locali
usano il profilo standard e raggruppano le sigle non previste in `Altro`. Una
configurazione `analysis_pasta_types` esplicita sul locale ha sempre precedenza.
Il prezzo configurato continua comunque a contribuire agli incassi anche quando
la pasta confluisce in `Altro`.

Il fallback deve produrre avvisi nell'export: cambiare oggi un prezzo o una sigla
non deve modificare i giorni che possiedono gia uno snapshot, ma puo influire sui
giorni vecchi privi di snapshot. Non viene inventato un backfill retroattivo.

Il conteggio usa soltanto ordini attivi e archiviati. I log di cancellazione
servono a escludere correttamente ordini cancellati, non ad aggiungerli.

### 6.6 Magazzino, richieste e DDT

Il magazzino centrale gestisce un catalogo condiviso di prodotti e fornitori.
Catalogo e forzature di quantita sono mutazioni globali riservate ad Admin e
Simone; il Magazziniere esegue i flussi operativi.

Da `Inventario / Forza il sistema`, gli account con ruolo Admin possono inoltre
registrare uno scarto scegliendo prodotto, quantita intera e motivo
obbligatorio. Lo scarto decrementa atomicamente la giacenza senza permettere un
saldo negativo e produce un movimento `scarto_admin` con autore, causale e
saldo risultante. Locali, Magazziniere e Federico non possono eseguire questa
operazione. `Analisi magazzino` espone gli scarti come ultima colonna e li somma
per prodotto nel periodo selezionato.

Ogni variazione manuale della quantita eseguita da un amministratore richiede
una giustificazione obbligatoria. Il vincolo vale sia per la modifica rapida da
`Inventario / Forza il sistema` sia per la modifica completa della scheda
prodotto; il backend lo applica anche se il client viene aggirato. Motivazione,
autore, delta e saldo risultante restano nel movimento `forzatura_admin` e sono
consultabili nella cronologia. Una modifica della sola anagrafica, senza
variazione effettiva della quantita, non richiede una giustificazione e non crea
un falso movimento di stock.

La protezione generale dello stock e progressiva per non bloccare i prodotti
che possiedono gia un saldo storico negativo. Finche un prodotto resta sotto
zero, carichi e uscite continuano a essere registrabili; appena il saldo torna a
zero o positivo, evasione richieste e modifica/cancellazione dei carichi non
possono piu riportarlo sotto zero. Il controllo viene eseguito prima delle
operazioni con piu prodotti e nuovamente nell'aggiornamento atomico del singolo
saldo, restituendo un conflitto con quantita disponibile e richiesta.

Eccezione: i prodotti del fornitore `Gioia` (anagrafica magazzino, senza
distinzione tra maiuscole e minuscole e ignorando spazi esterni) possono
andare sotto zero in evasione e in modifica/cancellazione dei carichi.
Sono richiedibili anche oltre la disponibilita netta, che resta visibile
con il suo segno. Scarti e forzature manuali mantengono i propri vincoli.

Richieste merce:

```text
pending -> evasa -> confermata
pending -> annullata
```

- il locale crea la richiesta;
- la disponibilita mostrata tiene conto delle richieste pending degli altri
  locali;
- salvo Gioia, un prodotto con disponibilita reale zero resta visibile ma non puo essere
  selezionato; i comandi non superano mai la quantita disponibile;
- per i prodotti non Gioia, creazione e modifica vengono validate anche dal backend contro stock e
  prenotazioni `pending`: se la disponibilita e cambiata, il DDT non viene
  salvato e il locale riceve il nome del prodotto e la quantita ancora
  disponibile. Modificando un DDT, la quantita che quel DDT aveva gia prenotato
  resta riducibile o confermabile, ma non puo essere aumentata senza nuova
  disponibilita;
- il Magazziniere evade e lo stock viene decrementato;
- il locale conferma la ricezione o segnala un problema;
- conferma ed errore richiedono il nome della persona che ha controllato la
  merce; sul DDT vengono conservati nome, orario, esito e account utilizzato;
- ogni nuova segnalazione di errore accoda inoltre una mail operativa a
  `info@pastasciuttaroma.it`, con locale, DDT, data, controllore, account e
  motivo dell'errore, senza il riepilogo prodotti. L'invio avviene fuori dalla
  richiesta HTTP: un
  disservizio SMTP non blocca il locale e la notifica viene ritentata con
  attesa crescente fino alla consegna. Le credenziali del mittente esistono
  soltanto nelle variabili ambiente del backend;
- Admin, Simone e Magazziniere consultano i controlli per locale e mese nella
  pagina `Controlli trasporti`; il Magazziniere vi accede dalla propria home e
  riceve dal backend soltanto identificativo e nome dei locali necessari al
  filtro. Federico, locali e anonimi non vi accedono;
- il campo libero `extra` resta salvato nella richiesta originale. Dalla pagina
  `Analisi magazzino`, Admin, Simone e Magazziniere possono aprire la finestra
  sola lettura `Campi extra`, filtrarla per data di creazione e raggiungere il
  DDT a cui ogni annotazione appartiene; locali e Federico non accedono alla
  lettura globale;
- i DDT precedenti all'introduzione del controllo restano leggibili e mostrano
  esplicitamente che il nome non era registrato;
- il numero DDT e globale e allocato atomicamente;
- aprendo un DDT dallo storico, frecce visibili e tasti tastiera sinistra/destra
  consentono di passare al numero precedente o successivo senza tornare
  all'elenco; la sequenza resta limitata allo storico globale del Magazzino o
  allo storico del singolo locale da cui la bolla e stata aperta;
- l'annullamento e consentito soltanto mentre la richiesta e `pending`: la
  richiesta diventa `annullata`, sparisce dai flussi operativi e dai conteggi
  dell'Analisi magazzino, ma conserva DDT, articoli, quantita, autore e ora
  dell'annullamento;
- ogni modifica effettiva a una richiesta `pending` salva atomicamente autore,
  ora e versione prima/dopo di articoli e campo extra; un salvataggio identico
  non crea un falso evento;
- Simone consulta richieste annullate e DDT modificati nella pagina
  `Audit richieste merce`, filtrabile per mese e locale. La route e protetta
  dal backend sulla sua identita esatta: Admin generico, Federico,
  Magazziniere, locali e anonimi non accedono;
- i DDT storici che possiedono `updated_at` restano elencati, ma se precedono
  l'attivazione dello storico versioni mostrano solo il valore finale: il
  sistema non inventa retroattivamente il contenuto precedente.

Tutti gli elenchi prodotti del frontend usano lo stesso ordine canonico. Le
voci `Ragu di cinghiale`, `Cinghiale` e `Ragù di cinghiale` devono comparire tra
`Pomodori secchi` e `Pesto di pistacchi`, e `Ragù di chianina` subito sotto
`Cime di rapa`, in inventario, catalogo, nuova richiesta, carichi, DDT,
cronologia, fotografie e Analisi magazzino.

Carichi:

- registrano merce ricevuta dai fornitori;
- collegano fornitore, numero DDT, righe prodotto e allegato;
- modifica e cancellazione devono applicare il delta inverso corretto allo stock;
- i documenti storici del carico restano utili alle analisi anche dopo la
  scadenza dell'immagine.

Ogni variazione di stock deve produrre un movimento nel ledger
`stock_movements`, con prodotto, delta, saldo, causa, riferimento e autore. La
cronologia include gli scarti nel filtro causale e li evidenzia in rosso,
continuando a mostrare il motivo registrato dall'Admin. La cronologia puo
essere filtrata anche per locale: il collegamento usa l'identificativo della
richiesta/DDT e mostra quindi le sole evasioni attribuibili a quella sede;
carichi, scarti e forzature restano movimenti globali e compaiono selezionando
`Tutti i locali`. La
resistenza completa a crash e retry multi-documento resta un obiettivo P2 e non
deve essere data per garantita senza test specifici.

Ogni giorno alle `06:00 Europe/Rome` il backend salva inoltre una fotografia
immutabile dell'inventario centrale, con prodotto, quantita, unita e fornitore.
Le fotografie sono consultabili esclusivamente dall'identita Simone tramite la
pagina `Magazzino alle 06:00`; Admin generico, Federico, Magazziniere, locali e
anonimo non accedono. La data e univoca, quindi riavvii o piu processi non
creano duplicati. Se il backend riparte dopo l'orario e manca la fotografia del
giorno, la quantita delle 06:00 viene ricostruita come saldo corrente meno i
movimenti ledger successivi ed e mostrata esplicitamente come ricostruita, con
ora di acquisizione e numero di movimenti usati; non viene presentata come
fotografia puntuale.

Il DDT usa i dati anagrafici salvati nel locale; i fallback hardcoded servono
soltanto per sedi storiche che non possiedono ancora quei campi.

### 6.7 Documenti e upload

L'app gestisce fatture, versamenti, chiusure e relativi allegati, oltre alle
fatture globali collegate ai DDT. Gli upload:

- vengono salvati fuori dal repository in produzione;
- sono serviti tramite URL firmati con scadenza;
- devono essere validati per tipo, dimensione e percorso;
- non devono contenere credenziali o essere versionati in Git.

La retention di 90 giorni riguarda le foto, mai i dati registrati:

- fatture, versamenti, chiusure e carichi verso il magazzino passano in
  `archived_invoices`, `archived_versamenti`, `archived_chiusure` e
  `archived_carichi_magazzino`, senza scadenza; le foto vengono eliminate e
  `removed_images` ricorda quali esistevano;
- le pagine operative continuano a mostrare soltanto gli ultimi 90 giorni e non
  leggono gli archivi; i movimenti di stock restano intatti;
- per i carichi bevande viene rimosso il vecchio allegato, ma il documento
  strutturato resta al suo posto per lo storico.

Gli importi di versamenti e chiusure non hanno un campo proprio: se non sono
scritti nella descrizione esistono solo nella foto. Per i versamenti l'importo
viene letto dalla foto nel `Controllo versamenti` di Federico, descritto sotto. Anche per le fatture dei
locali la pagina invia fornitore, data e numero DDT, non l'importo.

La pagina `Notifiche` nell'hub `Controlli` di Federico elenca le chiusure non
caricate entro mezzanotte negli ultimi 14 giorni:

- un avviso per locale e giorno, solo a giornata finita, quando a mezzanotte manca
  la foto del report, quella dei piatti o entrambe. Prima di mezzanotte non segnala
  nulla;
- conta l'ultima chiusura del giorno, inviata dopo l'ultimo ordine o al massimo
  due ore prima: quella del pomeriggio da sola non basta, ma basta se la sera il
  locale e rimasto chiuso. Senza ordini il locale e considerato chiuso;
- una chiusura arrivata dopo mezzanotte non cancella l'avviso: il testo diventa
  `caricata in ritardo`, con giorno e ora. Vale per il giorno precedente se arriva
  prima delle 06:00, oppure per il giorno scritto se il locale ha cambiato la data;
- il calcolo avviene alla lettura. Il numero sulla Home e nell'hub conta solo gli
  avvisi non ancora aperti;
- non esistono email o notifiche push per questi avvisi;
- `GET /api/federico/notifications` e `POST /api/federico/notifications/read`
  sono riservate esclusivamente a Federico.

Dalle `Notifiche` Federico apre due pagine di controllo, entrambe sugli ultimi 30
giorni e riservate solo a Federico.

`Controllo versamenti` (`/federico/notifiche/versamenti`), con scelta del locale:

- confronta ogni numero **nero** della casella `VERS` del Report con l'importo
  scritto sulla foto del versamento; i numeri rossi non contano;
- legge soltanto le foto **senza descrizione** e soltanto la voce
  `TOTALE IMPORTO (EURO)`, con l'importo tutto a destra. Il conteggio delle
  banconote non viene usato. Piu scontrini nella stessa foto si sommano;
- la lettura avviene nel browser di Federico con Tesseract.js gia presente nel
  progetto: nessuna foto va a servizi esterni e nessun costo. Ogni foto si legge
  una volta sola e il risultato resta in `versamento_readings`;
- un importo e certo solo se piu letture della stessa riga vanno d'accordo. Se non
  lo e, la riga resta `Da guardare` e Federico scrive l'importo che vede: una sua
  conferma non viene mai sostituita da una lettura automatica;
- importi uguali si abbinano fino a tre giorni di distanza, importi diversi solo
  fino a un giorno. Il numero senza foto diventa `Manca la foto` dopo il giorno
  successivo; la foto senza numero nero e `Manca nel Report`;
- le foto con descrizione non si leggono. Quelle delle mance si ignorano; le altre
  compaiono come `Foto con descrizione` solo se il numero non ha un'altra foto;
- la pagina Versamenti dei locali resta invariata: nessun importo da inserire e
  nessuna traccia della lettura;
- route: `GET /api/federico/deposit-checks` e
  `PUT /api/federico/deposit-checks/{versamento_id}`, solo Federico.

`Controllo arrotondamenti` (`/federico/notifiche/arrotondamenti`) elenca, per tutti
i locali, i giorni chiusi con `ARR` oltre 5 euro in piu o in meno: lo stesso limite
che colora di rosso la cella nello `Storico chiusure`. Route
`GET /api/federico/rounding-checks`, solo Federico.

Il caricamento delle foto di chiusura mantiene inoltre un registro persistente
di soli metadati, separato dalla Diagnostica live. Per ogni tentativo registra
selezione, preparazione client, inizio invio, arrivo al backend, salvataggio o
errore, insieme a locale e identificativo dispositivo; non salva mai la foto o
il suo contenuto nel registro. Il locale vede soltanto messaggi operativi brevi
(`Invio in corso`, `Chiusura salvata`, `Chiusura non salvata`), mentre la pagina
`Controllo caricamenti` e la relativa lettura backend sono riservate
esclusivamente a Federico e Simone. Gli eventi client non consegnati vengono
ritentati best effort quando il dispositivo torna online e i metadati seguono la
stessa retention di 90 giorni delle chiusure.

### 6.8 Diagnostica e aggiornamenti client

La Diagnostica live e una vista operativa, non una fonte contabile. Mostra:

- stato e versione del backend;
- versioni frontend rilevate;
- dispositivi dei locali attualmente online;
- WebSocket, latenze, chiamate ed errori recenti.

I dispositivi offline non devono affollare la vista principale e non devono
generare da soli un avviso sullo stato generale. I locali online sono mostrati
come elenco compatto espandibile; selezionando un dispositivo si apre il
dettaglio con attivita, versione, pagina corrente, errori, rete, batteria e dati
tecnici disponibili. In condizioni normali la vista non mostra badge positivi:
l'assenza di avvisi indica che non sono state rilevate anomalie.

Modello preciso, batteria e stime di rete sono telemetria best-effort: vengono
raccolti solo quando il browser li espone e la loro assenza non e un errore. La
posizione fisica non viene raccolta. Admin e Simone possono assegnare un nome e
un modello descrittivo persistenti al dispositivo; Federico consulta gli stessi
dettagli in sola lettura. L'identita del locale viene risolta lato backend a
partire dall'account autenticato.

Heartbeat, latenze ed errori frontend sono mantenuti prevalentemente in memoria
e si azzerano al riavvio backend. Solo i nomi/modelli assegnati manualmente e il
registro specifico dei tentativi di caricamento chiusure sono conservati nelle
rispettive collezioni Mongo dedicate.

Il frontend controlla la versione pubblicata e puo ricaricarsi una volta quando
rileva un bundle nuovo. Le pagine ricordano in `sessionStorage` la posizione di
scorrimento e, dopo un refresh, tornano al punto precedente quando il layout lo
consente.

### 6.9 Creazione di un nuovo locale

Solo Simone puo creare un locale dall'interfaccia dedicata. Sono obbligatori:

- username univoco;
- nome locale univoco;
- password iniziale;
- sigla Excel univoca da 1 a 4 caratteri;
- uno o due bollitori;
- indirizzo, CAP e citta;
- scelta opzionale per Monitor Clienti.

Un locale con ruolo `restaurant` entra automaticamente in:

- selettori Admin/Federico;
- isolamento ordini e Report;
- Numeri e relative medie;
- workbook Analisi mensile, con un foglio dedicato e una colonna in `Totali`;
- richieste merce e intestazione DDT;
- configurazione generica di bollitori e Monitor Clienti.

La gestione bevande non fa parte del form di creazione. Le funzioni
specificamente legate al catalogo bevande di Flaminio non vanno considerate
automaticamente abilitate per una nuova sede.

### 6.10 Laboratorio

Il Laboratorio e accessibile esclusivamente all'account Simone ed espone
esperimenti isolati dalla logica operativa. Una prova non puo modificare ordini,
Report, magazzino o documenti reali senza una successiva implementazione
esplicitamente approvata e testata.

La pagina Annotazioni paste e una pagina di statistiche con tre schede:

- `Numeri`, quella di apertura: paste, asporto, consegne e aggiunte con confronto
  sul periodo precedente di pari durata; confronto tra locali (paste, asporto,
  consegne); classifiche di consegne, formati, aggiunte e richieste; per ogni
  pasta le richieste principali, l'asporto e gli `XL`;
- `Insegna le sigle`: Da interpretare e Da confermare;
- `Dettaglio`: Tutte le sigle, Frasi complete e Probabili comande.

Solo in questa pagina, per scelta del titolare, si contano anche le paste `XL` e
quelle scritte con lettere ripetute (`CAAARB`) o due lettere vicine invertite
(`CABR`), se corrispondono a una sola sigla del listino. Ogni altra riga che non
inizia con una pasta del listino resta fuori e il suo numero e dichiarato. Report
e Analisi mantengono il riconoscitore rigido: i totali possono quindi differire e
la pagina lo spiega. Una pasta con `TA` e una piattaforma conta solo tra le
consegne, cosi asporto e consegne si possono sommare.

Il parser semantico v4 separa:

- testo sorgente, sempre conservato;
- testo utile senza numeri;
- pager, quantita e numeri contestuali;
- segnali confermati (`TA`, `C`, `S`, `F`, `CHIUSA` e il codice formato `RIG`);
- vocabolario di partenza, dove sigle diverse hanno lo stesso significato:
  Deliveroo (`DEL`), Glovo (`GLO`, `GLV`, `GLOV`, `GLOVO`), Just Eat (`JUST`),
  formati (`SPAG`, `PAP`, `FUS`, `STROZ`, `TROC`, `PENNA` e varianti) e aggiunte
  (`PARM`, `PEC`). Deliveroo, Glovo, Just Eat e parmigiano sono confermati dal
  titolare; formati e pecorino sono dedotti e marcati `observed_code`. Un
  ingrediente dopo `NO`, `SENZA`, `POCO` o `PIU` non e mai contato come aggiunta;
- richieste letterali come `NO PEPE`, `SENZA GUANCIALE` e `BEN COTTA`;
- bersagli equivalenti confermati tramite allowlist versionata: per esempio
  `NO GUANC`, `NO GUANCIALE` e `SENZA GUANCIALE` alimentano lo stesso concetto
  `Senza guanciale`, mantenendo visibili forme sorgente e conteggi;
- frammenti ancora da interpretare, ai quali non viene assegnato un significato
  inventato. `T`, finche non viene chiarito, resta esplicitamente sconosciuto.

In `Da interpretare` Simone puo insegnare qualunque parola o espressione fino a
sei parole, collegandola a un significato esistente o creandone uno nuovo in una
famiglia. L'insegnamento vale anche per il passato, si puo annullare e non puo
sostituire una regola fissa. La scheda Numeri si aggiorna da sola; le liste delle
altre schede si ricalcolano quando Simone preme Aggiorna.

Tutte le sigle espone le varianti effettivamente scritte sotto
il concetto canonico. La similarita testuale viene usata soltanto per proporre
a Simone coppie osservate nello stesso contesto semantico; non produce mai una
fusione automatica. Simone puo confermare `Uguali`, registrare `Diverse` per non
ricevere nuovamente la proposta, oppure annullare entrambe le decisioni.
Un alias confermato viene applicato retroattivamente alle statistiche del
periodo senza modificare le descrizioni originali.
La pagina deve poter restare aperta durante il servizio senza rallentare la
Cassa. Per questo non legge mai gli ordini: ogni notte alle 03:30 (Roma) vengono
preparati i conteggi del giorno chiuso in `lab_pasta_annotation_daily_counts`,
cioe quante volte ogni pasta e stata scritta con ogni nota. Le date arrivano fino
a ieri. All'avvio il backend recupera i giorni mancanti fino a 732 giorni, uno al
secondo e dal piu recente; finche mancano giorni la pagina lo dichiara. Gli
ultimi tre giorni vengono ripreparati ogni notte. I conteggi salvano le note come
sono scritte e non il loro significato: vocabolario e decisioni di Simone si
applicano in lettura e valgono subito anche per il passato. Se cambia il
riconoscimento delle paste va alzata `PASTA_ANNOTATION_COUNTS_VERSION`.
L'intervallo massimo resta 366 giorni. Il confronto compare solo se il periodo
precedente e coperto per intero. Insegna e Dettaglio elencano al massimo le 200
voci piu scritte e dichiarano quante sono in tutto. Le modifiche ai filtri
restano in bozza finche Simone non preme Aggiorna.
Espone sia il numero di paste coinvolte sia, quando esiste un pager affidabile,
il numero di comande ricostruite. Una comanda probabile richiede stesso locale,
giornata e pager, massimo 90 secondi tra righe adiacenti e numeri ordine distanti
al massimo 8. La ricostruzione e dichiarata non autoritativa.

Lo storico operativo resta in sola lettura: il Laboratorio non salva o modifica
ordini. Le sole scritture avvengono nelle collection isolate
`lab_pasta_annotation_aliases`, `lab_pasta_annotation_dismissals` e
`lab_pasta_annotation_meanings`, con autore e data, e nei conteggi giornalieri
`lab_pasta_annotation_daily_counts`, che si possono sempre ricostruire. Le route GET, POST e DELETE restano riservate esclusivamente a
Simone. Quando la Memoria operativa viene attivata, alias confermati e parser
condiviso vengono raccolti come configurazioni versionate, insieme alle parole
insegnate in `lab_pasta_annotation_meanings`; fatti e snapshot mantengono il raw
necessario a ricalcolare regole future.

Lo Scanner documenti esegue OCR italiano nel browser su fotografie di DDT,
fatture e note di credito. La foto non viene inviata al backend e gli asset OCR
sono inclusi nel build, senza dipendenze da servizi cloud. Il testo estratto
viene confrontato in sola lettura con `suppliers` e `products` del Mongo
dell'ambiente corrente; sulla VPS usa quindi automaticamente i cataloghi reali.
Numero, data, quantita, prezzo unitario, totale riga e totale documento derivano
esclusivamente dal testo OCR e i campi incerti restano correggibili.

La conferma di una prova non crea carichi, fatture, richieste o movimenti stock.
Scrive soltanto nelle collection isolate `lab_document_scan_feedback` e
`lab_document_aliases`: conserva hash del testo, metadati strutturati, brevi
righe sorgente e associazioni confermate fornitore/prodotto. Non conserva la
foto ne il testo OCR integrale. Le associazioni confermate vengono riutilizzate
nelle prove successive; l'ultimo prezzo osservato puo essere registrato come
evidenza, ma non deve mai compilare un prezzo assente dal documento.

## 7. Fonti di verita e semantica dei dati

| Dominio | Fonte operativa | Regola |
|---|---|---|
| Identita e locali | `restaurants` | Password solo come hash; ruolo e metadati tenant sono autoritativi |
| Ordini correnti | `orders` | Un solo tenant, numero attivo univoco |
| Ordini chiusi | `archived_orders` | Contano nello storico e nelle analisi |
| Ordini cancellati | log di cancellazione | Audit soltanto; non contano in Numeri/Analisi |
| Report cassa | `cash_daily_counts` | Un documento per locale e data di Roma |
| Report bevande | `beverage_daily_counts` | Una riga per locale, data e sigla |
| Dizionario paste | dizionario per locale + snapshot giornaliero | Lo snapshot congela interpretazione e prezzi dello storico |
| Listino bevande | `beverage_price_dictionary` + snapshot sulla riga Report | Prezzi per locale; sigle e nomi restano fissi |
| Stock | `products` | Quantita corrente, verificabile tramite ledger |
| Movimenti stock | `stock_movements` | Registro delle variazioni, non sostituisce la quantita corrente |
| Fotografie stock ore 06:00 | `warehouse_inventory_snapshots` | Copia immutabile giornaliera; gli eventuali recuperi tardivi dichiarano la ricostruzione dal ledger |
| Allegati | filesystem `UPLOADS_DIR` + riferimento Mongo | Database e filesystem devono restare coerenti |
| Tentativi upload chiusure | `upload_attempts` | Soli metadati e fasi; `server_saved` conferma il salvataggio effettivo |

Distinzioni obbligatorie:

- `hidden_generale` nasconde una pasta dal Tablet Generale ma non la cancella e
  non la esclude dall'analisi;
- la cancellazione reale la esclude dai conteggi e conserva l'evento di audit;
- una correzione manuale non deve essere presentata come dato automatico;
- un campo assente non deve essere trasformato silenziosamente in un valore
  storico certo;
- valori derivati devono essere ricalcolabili dalle fonti documentate.

## 8. Requisiti non funzionali

### 8.1 Affidabilita

- Un errore WebSocket non blocca il lavoro grazie al polling.
- Un errore di cleanup non blocca il reset notturno.
- Un errore di export non modifica i dati operativi.
- Un deploy non esegue seed o reset automatici degli account.
- Il mancato reset di mezzanotte viene recuperato al boot.
- Le future funzioni di Memoria operativa devono poter fallire senza cambiare
  login, ordini, Report, magazzino o reset.
- Le Fasi 0-6 della Memoria restano un pacchetto autonomo e disabilitato: il
  backend operativo non lo importa. I collector acquisiscono ordini, Report,
  magazzino, configurazioni e i dati scritti di fatture, versamenti e chiusure
  (mai le foto), anche dai mesi passati ancora conservati dall'app, protetti da doppio interruttore, epoch, ruoli
  Mongo read-only, lock, batch limitati, raw sanificato, watermark, versioni
  bitemporali e quarantena. Snapshot giornalieri versionati espongono
  provenienza, copertura e gap senza inventare dati mancanti. Il runner separato
  applica dry-run, backoff, circuit breaker e limiti di latenza/storage.
  Cancellazioni fisiche vengono dichiarate soltanto al termine di scansioni
  complete. Il servizio non e ancora installato o attivo sulla VPS.

### 8.2 Sicurezza

La baseline P0-A lato codice comprende:

- `JWT_SECRET` obbligatorio, senza fallback insicuro;
- CORS a allowlist in produzione;
- documentazione FastAPI disabilitata in produzione;
- account privilegiati senza seed/reset HTTP;
- gestione account privilegiati tramite comando offline;
- controlli backend per mutazioni globali;
- WebSocket con ticket monouso e controllo Origin;
- upload con URL firmati e path controllato;
- rate limit sul login;
- rimozione dal runtime delle route di simulazione e dei dati di test versionati.

P0-A e P0-B sono operativi in produzione dal 17 luglio 2026. Stato, verifiche e
procedura di riferimento sono conservati in
`memory/security/P0_VPS_RUNBOOK.md`.

### 8.3 Prestazioni

- Le query analitiche annuali devono essere aggregate/prefetchate, non eseguite
  una volta per giorno e locale.
- Liste e storico devono avere limiti o filtri coerenti col volume previsto.
- Preparazione e salvataggio OpenPyXL dell'Analisi annuale devono avvenire fuori
  dall'event loop del backend; una sola generazione per processo puo essere
  attiva, cosi richieste duplicate non moltiplicano CPU e memoria.
- Il workbook Excel viene oggi costruito in memoria: va monitorato con la crescita
  di anni e locali.
- Diagnostica e future analisi non devono saturare MongoDB operativo.

### 8.4 Compatibilita e UX operativa

- Le pagine principali devono restare usabili su tablet e desktop.
- Un nuovo locale non deve richiedere nuove route o copie di pagina.
- Gli aggiornamenti live non devono far scomparire input non salvati.
- Le pagine lunghe devono ripristinare lo scroll dopo refresh.
- Il testo visualizzato deve usare nomi operativi comprensibili, non etichette
  tecniche o celebrative.

## 9. Test e criteri di rilascio

Ogni modifica deve partire dalla lettura di questo PRD e del changelog recente.
Il livello di test cresce col rischio.

Baseline automatica:

- controllo igiene repository e segreti ad alta confidenza;
- compilazione backend e controllo errori Python evidenti;
- suite backend isolata, che non puo raggiungere alcun database;
- test frontend;
- build frontend di produzione.

Per aree sensibili servono inoltre test mirati:

- auth/ruoli: matrice ruoli e isolamento tenant;
- ordini: concorrenza, numeri manuali, cancellazioni e mezzanotte;
- Report: giorno corrente/storico, riporti, override e piu schede;
- Numeri/Analisi: ordini cancellati, deduplica, snapshot, mesi e nuovi locali;
- magazzino: delta stock, retry, modifica/cancellazione e ledger;
- upload: tipo, dimensione, firma, scadenza e path traversal;
- deploy: backup, smoke test multi-ruolo e rollback.

I test che scrivono partono solo contro un server e un database usa e getta su
questo computer. `backend/tests/live_guard.py` controlla indirizzi, nome del
database, etichetta creata dal seed e collegamento tra i due, e ferma tutto prima
della prima scrittura. Istruzioni in `security/test_credentials.md`.

I dettagli dell'ultima esecuzione dei test appartengono al changelog, non a
questo PRD.

## 10. Stato sicurezza e rilascio

Al 6 agosto 2026:

- il refactor backend e operativo e `server.py` resta compatibile con l'entrypoint
  esistente;
- P0-A e P0-B sono implementati e verificati in produzione;
- HTTPS, redirect HTTP, backend su bind locale, firewall e WSS autenticato sono
  operativi secondo il runbook P0;
- il P1 e approvato ma il rollout ordinato delle sue fasi non e ancora iniziato;
- la revoca mirata Admin e attiva dal 6 agosto 2026, senza rendere completa la
  Fase 4 P1 generale.
- le formule numeriche di Report, chiusure e Analisi sono valutate da parser
  limitati a `+`, `-`, `*`, `/` e parentesi, con limiti di lunghezza e
  complessita; `eval`, `Function`, potenze e divisione intera non sono ammessi;
- il campo VERS viene sanitizzato anche dal backend prima del salvataggio e il
  frontend lo interpreta in un `template` inerte, conservando soltanto testo e
  span nei colori nero/rosso supportati.

Nessuna modifica alla produzione deve essere eseguita mentre i locali lavorano
se richiede logout globale, rotazione segreti, migrazione file o possibile
interruzione.

## 11. Limiti e debiti noti

- La revoca delle sessioni passa solo dal cambio password: mancano il logout
  globale dedicato e la disattivazione di un account.
- Il `PasswordGate` frontend non e un controllo di sicurezza reale.
- Diagnostica e heartbeat non sono log persistenti.
- Giorni storici senza snapshot del dizionario possono usare il listino corrente
  come fallback e devono essere segnalati.
- `sera = 0` nelle bevande e semanticamente ambiguo.
- L'Excel annuale e costruito interamente in RAM.
- Alcuni warning React Hook preesistenti indicano debito di manutenzione; non
  sono stati classificati come blocchi operativi, ma vanno corretti con test
  mirati.
- Integrita crash-safe/idempotente delle operazioni multi-documento di stock e
  file resta parte dell'hardening P2.
- Create React App e dipendenze backend sovradimensionate restano debito tecnico,
  non requisito funzionale.

Questa sezione deve contenere limiti reali del prodotto corrente. Idee non
implementate e lavori futuri vanno nei documenti dedicati.

## 12. Documenti collegati

- `memory/INDEX.md`: mappa, ordine di lettura e stato sintetico.
- `memory/CHANGELOG_MULTI_AGENT.md`: modifiche recenti e test eseguiti.
- `memory/CHANGELOG_MULTI_AGENT_ARCHIVE.md`: storico meno recente.
- `memory/TODO.md`: coda sintetica dei lavori aperti.
- `memory/plans/FEATURE_BACKLOG_DETAILS.md`: analisi estese del backlog.
- `memory/security/P1_SECURITY_RUNBOOK.md`: piano operativo P1 approvato.
- `memory/security/SECURITY_HARDENING_PLAN.md`: quadro sicurezza P0-P3.
- `memory/security/P0_VPS_RUNBOOK.md`: stato e riferimento del P0 concluso.
- `memory/operational-memory/OPERATIONAL_MEMORY_DESIGN.md`: contratto della
  Memoria operativa isolata; Fasi 0-6 implementate localmente ma non attive.
- `memory/operational-memory/MEMORY_PHASE0_RUNBOOK.md` ...
  `MEMORY_PHASE6_RUNBOOK.md`: perimetro, guardie, test e limiti delle fasi.
- `memory/operational-memory/MEMORY_VPS_ROLLOUT_RUNBOOK.md`: rollout futuro,
  subordinato al gate MongoDB SCRAM P1.
- `memory/archive/refactor_plan_server_py.md`: piano completato del refactor.
- `LOCAL_DOCKER.md` e `LOCAL_NATIVE.md`: ambienti locali.

## 13. Regola di manutenzione

Aggiornare questo PRD quando cambia un contratto del prodotto, un ruolo, una
fonte di verita, un flusso operativo o un limite noto. Non aggiungere qui il
diario di ogni fix.

Ogni modifica al codice o ai documenti operativi deve comunque ricevere una voce
nel changelog. Nessun documento del repository deve contenere credenziali reali.
