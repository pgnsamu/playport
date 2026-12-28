# PlayPort sul Pi 4 · stream 111

## Avvio locale

Lo script personale [avvia-cluster.sh](../avvia-cluster.sh) è escluso da Git e contiene le impostazioni wireless inserite sul Pi. Il modello distribuibile è [launcher.example.sh](../cluster/launcher.example.sh). Mantieni il file personale con permessi 700. Dopo una nuova build esegui i comandi dalla radice di PlayPort, a sessione CarPlay ferma.

~~~bash
./cluster/build.sh
./avvia-cluster.sh
~~~

Lo script usa la distribuzione Java compilata e serve la nuova UI da build/cluster-web. La directory di lavoro build/lab-view collega l’identità esistente e la build isolata. La modalità sperimentale richiede CLUSTER_LAB con percorso assoluto di proprietà dell’utente e permessi 0700. Lasciando CLUSTER_LAB assente nel normale avvio PlayPort, il tap locale resta inattivo. Per ripristinare il comando abituale arresta solo il server del laboratorio con Ctrl+C. La precedente build web/dist resta disponibile.

Sul Pi sono necessari GStreamer, i plugin good e bad, libav, gst-launch, Wayland, FFmpeg, Python 3 con PyGObject e Pillow, Chromium e Node. Il builder può estrarre i pacchetti dei typelib GStreamer sotto build/gst. Sul Pi le librerie runtime erano già presenti. Con OS diverso installa i typelib della distribuzione. Lo script usa il bridge Bluetooth già esistente nella cartella adiacente DashPlay.

## Renderer

In un secondo terminale del desktop, dalla radice di PlayPort, esegui un solo renderer per volta.

~~~bash
node cluster/chrome.cjs
python3 cluster/stream.py hw
python3 cluster/stream.py sw
~~~

Termina il renderer con Ctrl+C. Il primo comando apre Chromium in un profilo temporaneo Wayland con CDP su pipe. Il viewer locale recupera il link personale tramite viewer.sock nella directory privata, carica la pagina senza parametri sensibili e usa il valore già richiesto dal WebSocket autenticato. Per HTTPS nel profilo di prova la deroga riguarda solo lo SPKI del certificato letto dal servizio locale. Essendo un profilo dedicato, i contatori GPU e la cache descrivono quella specifica istanza. Con un profilo già autorizzato apri il percorso /?clusterOnly=1 sulla stessa origine. La connessione conserva l’autenticazione di PlayPort.

| Parametro nella pagina | Risultato |
|---|---|
| ?clusterOnly=1 | Viewer 111 indipendente. Nessun decoder 110, nessun motore audio o microfono |
| ?clusterOnly=1&diag=1 | Misure di frame, canvas, layout e viewport sopra al video |
| ?clusterOnly=1&grid=1 | Griglia, diagonali, quadrati, cerchi e pixel alternati, anche senza iPhone |

Lo stream 110 resta nella negoziazione a 800 × 480 e 30 fps nelle prove. Chiudi i viewer normali durante le misure. Con la pagina standard i due schermi, l’audio e i controlli restano disponibili. Il viewer 111 filtra anche nel server per evitare la trasmissione al client dei payload di altri stream. La pagina continua a ignorarli se raggiunge un server precedente.

## Configurazione da file

Imposta le variabili nello script prima dell’avvio. L’iPhone legge /info a ogni nuova negoziazione. Dopo una modifica riavvia l’istanza del laboratorio e attendi CarPlay. Se non riparte automaticamente, a veicolo fermo riapri la connessione CarPlay già associata e la navigazione in Waze. Tieni la stessa scena con lo stesso zoom e orientamento per confrontare la grafica.

| Variabile | Default del laboratorio | Significato |
|---|---|---|
| CLUSTER_RESOLUTION | 1080 | lato del quadrato in pixel |
| CLUSTER_WIDTH, CLUSTER_HEIGHT | come RESOLUTION | pannello rettangolare opzionale |
| CLUSTER_FPS | 30 | maxFPS pubblicizzato da 30 a 60 in passi da 5 |
| CLUSTER_WIDTH_MM, CLUSTER_HEIGHT_MM | 127, 127 | dimensioni fisiche dichiarate separatamente |
| CLUSTER_SCALE | 100 | percentuale 25–100 applicata alla risoluzione e arrotondata a multipli di 8 |
| CLUSTER_SAFE | valore precedente | margini sinistra,alto,destra,basso in pixel dello stream dopo la scala |
| CLUSTER_MARKER_X, CLUSTER_MARKER_Y | centro safe area | sposta il centro accorciando l’area vicino ai bordi |
| CLUSTER_MODE | MAP | MAP, INSTRUMENTS o TURN_CARD. Il telefono sceglie come gestire l’URL iniziale |
| CLUSTER_CODEC | H264 nello script | H264 oppure H265/HEVC come capacità globale della sessione |

La scala modifica i pixel richiesti. La posizione del marker è una richiesta indiretta tramite safe area. AirPlayInfoPlist annuncia HEVC per la sessione intera. Il tap, il confronto e i profili GStreamer usano H.264. La riga maxFPS esprime un limite dichiarato, il contatore di ingressi misura il ritmo effettivo. Il target di 127 mm × 127 mm per 1080 pixel corrisponde a 216 PPI.

## Catena video e causa dell’ellisse

1. CarPlayServer costruisce main e cluster. AirPlayInfoPlist pubblica due display con UUID separati, pixel, dimensioni fisiche, maxFPS, viewAreas, safeArea e initialURL. L’iPhone apre i flussi in SETUP.
2. CarPlayMediaEngine.onScreen associa il tipo 110 o 111 a ScreenStream e registra il recupero. Il comando forceKeyFrame per 111 include l’UUID del display alternativo. ScreenStream separa configurazione e dati, converte le lunghezze NAL in prefissi Annex B e passa il contenuto a MediaSink. Il percorso di autenticazione rimane quello dell’applicazione.
3. WebBridge inoltra il video già compresso, con il tipo dello stream. Wire rileva IDR e serializza little endian. La dimensione iniziale WebSocket deriva dalla configurazione. Il file SPS, FFprobe e VideoFrame misurano il contenuto reale. Il campo PTS del protocollo WebSocket è a zero. Il banco cronometra gli accessi, senza assumere che la frequenza pubblicizzata coincida con l’arrivo.
4. WebHub ripete i parametri a chi entra tardi e aspetta il keyframe per ciascuno stream. La vecchia variabile di readiness era condivisa, quindi un IDR 110 poteva abilitare delta 111. Il nuovo WebSocket clusterOnly filtra setup, replay, pacchetti e richieste di recupero. Il messaggio audio di un client normale segue il percorso originale.
5. Il browser riceve il messaggio via ws.ts e protocol.ts. VideoPlayer usa la descrizione avcC/hvcC, converte Annex B in AVCC e passa i chunk a VideoDecoder. Il canvas usa displayWidth e displayHeight. Il contenitore quadrato centra il canvas e applica il cerchio separatamente dal rapporto d’aspetto video.
6. La precedente build locale in web/dist conteneva il flag clusterOnly con guardie sui decoder e sull’audio. I sorgenti tracciati avevano invece il pannello di debug, con canvas iniziale 1920 × 720, regola 1:1 e nessun percorso indipendente. Nella build locale due Object.assign successivi impostavano prima il quadrato poi width e height al 100% in un flex verticale che teneva spazio per lo stato. Il secondo assegnamento annullava il primo. La proprietà inline border-radius al 50% agiva su 1920 × 1053, indipendentemente dal bitmap. Il CSS aspect-ratio non può correggere due assi già dimensionati. Il calcolo del fit del display principale riguardava un altro canvas.

La prova cluster/geometry.py verifica il layout su Chromium. Confronta il file grid.png con il display. Misura il diametro orizzontale e verticale dello stesso anello con un righello, sulla superficie attiva. Differenze oltre la precisione della misura indicano uno scaling fisico a valle. L’EDID descrive il pannello, la misura con il righello serve per il comportamento del monitor. Riporta lo zoom Chromium al 100% con Ctrl+0 nella sessione kiosk se vuoi un pixel del pattern per pixel di uscita.

## IPC e GStreamer

La diramazione opzionale è CarPlayMediaEngine → MediaSink/WebBridge → ClusterTap → socket Unix locale 111.sock → appsrc → h264parse → decoder → waylandsink. Sono ammessi un lettore e una coda Java di otto access unit. Non aprire la cattura durante la prova GStreamer. All’ingresso, a ogni riaggancio e dopo saturazione, il percorso attende un IDR e recupera i parametri. Il thread socket gestisce la richiesta di keyframe e la scrittura. Il watchdog chiude il lettore bloccato. Python ricrea la pipeline dopo disconnessione. Nessuna porta video supplementare.

Ogni record è big endian con arrivo monotono Java in ns (u64), lunghezza avcC (u32), lunghezza AU Annex B (u32), avcC se presente e AU. Ogni IDR porta il setup più recente. Il reader estrae tutti gli SPS/PPS avcC e li antepone senza ricodifica. Il byte stream locale e la creazione del buffer appsrc richiedono copie compresse. Il decoder hardware negozia DMA-BUF quando il compositor e il sink lo accettano. Le caps e i contatori GPU distinguono il trasporto da una garanzia di zero copie su tutto il desktop. La pipeline software consente videoconvert per la negoziazione del sink. L’opzione --sink gl è disponibile per prove OpenGL successive. Per un motore grafico con texture si può consegnare lo stesso GstBuffer a un appsink e verificare import EGL, lifetime, stride, modificatori e sincronizzazione. La pipeline di misura mostra un video quadrato su Wayland e usa la cornice del sink. Il ritaglio circolare e il pattern sono implementati sul viewer Chromium.

## Riproduzione delle misure

~~~bash
python3 cluster/series.py 1080a none chrome sw hw
python3 cluster/capture.py build/lab/scena1
python3 cluster/probe.py
python3 cluster/report.py
~~~

Ogni etichetta è monouso. Le prove usano 15 s di stabilizzazione e almeno 60 s di misura. Per ripetere una prova cambia il suffisso. Controlla prima profilo, formato e caps con gst-inspect-1.0, v4l2-ctl e una breve riproduzione locale del campione in fakesink. Se il formato eccede i limiti riscontrati, salta il decoder interessato. I test reali richiedono il desktop Wayland del Pi, accesso a /dev/video10 e lo stream 111 attivo. Imposta CLUSTER_LAB anche nel terminale dei renderer se cambi directory. Il renderer hardware usa v4l2h264dec. Quello software usa avdec_h264. La prova Java richiede tutti i viewer chiusi. Salva i dati in build/lab prima di una pulizia Gradle.

La cattura salva 111.h264 con SPS/PPS, 111.avcc, frames.csv, probe.json e headers.txt. L’hash del NAL aggregato su un IDR individua il frame identico nel canvas e nel file. frame.json contiene layout, stride, offset, formato e geometria. webcodecs.raw precede drawImage. canvas.png è a risoluzione interna. chromium.png è la superficie CDP del kiosk. match.h264, match.yuv e match.png sono il campione corrispondente e la decodifica FFmpeg. Il file ffmpeg.png rappresenta il primo IDR della registrazione e può differire. Il confronto centrale esclude la maschera e si applica al mapping 1:1. L’opzione --reference di geometry.py decodifica il campione anche con WebCodecs in modalità software. Verifica il nome effettivo restituito da Media. Il file H.264 grezzo non ha la sequenza temporale AirPlay. Per fps e bitrate usa frames.csv e i contatori del server.

Il frontend espone clusterStats(), capture111(), read111() e resume111() alla sola pagina. La cattura congela il frame per lo screenshot e richiede una nuova immagine 111 alla ripresa. Per usare la griglia locale apri il viewer con grid=1 oppure esegui python3 cluster/geometry.py. Le catture contengono la mappa. La directory di laboratorio è privata e ignorata da Git.
