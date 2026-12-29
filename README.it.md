# Lab Sicurezza OT/ICS — Modbus: PLC, HMI e attacco non autenticato

> Un laboratorio OT/ICS costruito da zero per dimostrare l'insicurezza
> strutturale del protocollo Modbus: un PLC che controlla un processo fisico,
> un'HMI che lo supervisiona, l'analisi del traffico in tempo reale e un attacco
> non autenticato che comanda l'impianto scavalcando l'operatore.

**Autore:** Gaetano Saporiti · **Stack:** 100% open source · **Ambiente:** lab VirtualBox isolato

🇬🇧 English version: [README.md](README.md)

---

## ⚠️ Disclaimer

Questo progetto gira interamente in un **laboratorio isolato e virtualizzato** ed
è a scopo **esclusivamente didattico e di ricerca difensiva**. Non usare queste
tecniche contro sistemi che non possiedi o che non sei autorizzato a testare.
Attaccare sistemi di controllo industriale reali è illegale e pericoloso.

---

## Panoramica

Negli ambienti industriali (OT, Operational Technology) i PLC controllano
macchinari fisici, mentre le HMI permettono agli operatori di supervisionarli.
Molti di questi sistemi usano protocolli nati decenni fa per reti isolate e
affidabili, non per la sicurezza: Modbus ne è l'esempio più diffuso.

L'obiettivo del lab era passare dalla teoria alla pratica: non leggere che
"Modbus è insicuro", ma **dimostrarlo** costruendo l'impianto e attaccandolo.

Il processo simulato è volutamente semplice ma realistico: un **serbatoio con
una pompa**. Pompa accesa, il livello sale; pompa spenta, scende. Così l'effetto
di ogni comando — legittimo o malevolo — è immediatamente visibile.

---

## Architettura

```
  ┌─────────────────────────────┐              ┌─────────────────────────────┐
  │  Kali Linux — 10.0.2.7      │              │  Ubuntu Server — 10.0.2.4   │
  │  Attaccante + postazione HMI│              │  OpenPLC — runtime PLC      │
  │                             │  Modbus TCP  │  Logica serbatoio (ST)      │
  │  • FUXA   (HMI/SCADA)       │◄────:502────►│  Server Modbus :502          │
  │  • Wireshark (analisi)      │  in chiaro,  │                             │
  │  • pymodbus  (attacco)      │  senza auth  │        │                    │
  └─────────────────────────────┘              │        ▼                    │
                                               │  Processo: serbatoio + pompa│
                                               └─────────────────────────────┘
```

Due VM su una rete NAT isolata di VirtualBox. L'unico collegamento è Modbus TCP
sulla porta 502, **senza autenticazione né cifratura**: è lì che si concentra la
debolezza sfruttata nel lab.

![Il lab in azione: l'HMI FUXA a sinistra, Wireshark che cattura il Write Single Coil (ff00) non autenticato a destra](docs/images/fuxa-wireshark-write-coil.png)

---

## Stack tecnologico

| Componente           | Software                        | Ruolo                                     |
|----------------------|---------------------------------|-------------------------------------------|
| Virtualizzazione     | VirtualBox                      | Due VM su rete NAT isolata                |
| PLC                  | OpenPLC v3                      | Esegue la logica, espone il server Modbus |
| Logica di controllo  | Structured Text (IEC 61131-3)   | Programma serbatoio/pompa                 |
| HMI / SCADA          | FUXA                            | Supervisione e comando operatore          |
| Analisi traffico     | Wireshark                       | Cattura e decodifica pacchetti Modbus     |
| Attacco              | Python + pymodbus               | Comando diretto del PLC via Modbus        |
| OS attaccante        | Kali Linux                      | Postazione offensive                      |
| OS del PLC           | Ubuntu Server 24.04 LTS         | Host del runtime OpenPLC                  |

---

## Fase 1 — Costruzione del PLC

Installazione di OpenPLC sulla VM Ubuntu (compila il runtime e lo registra come
servizio systemd):

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/thiagoralves/OpenPLC_v3.git
cd OpenPLC_v3
./install.sh linux
```

La web UI risponde sulla porta `8080` (credenziali di default `openplc`/`openplc`).
In **Settings**, verifica che il **Modbus Server** sia attivo sulla porta `502`.

Il processo è descritto in un programma **Structured Text**
([`src/pompa.st`](src/pompa.st)):

```
PROGRAM prog0
  VAR
    pompa AT %QX0.0 : BOOL;
    livello AT %QW0 : INT;
  END_VAR
  IF pompa AND livello < 1000 THEN
    livello := livello + 1;
  ELSIF NOT pompa AND livello > 0 THEN
    livello := livello - 1;
  END_IF;
END_PROGRAM
```

Le due variabili sono i punti che HMI e attaccante leggono/scrivono via Modbus:

- `pompa` — un **coil** (`%QX0.0`), bit on/off: l'attuatore.
- `livello` — un **holding register** (`%QW0`), intero 0–1000: la misura di processo.

Carica il programma nella web UI, compila e avvia con **Start PLC**.

---

## Fase 2 — HMI e supervisione

Installazione di FUXA come container Docker su Kali:

```bash
sudo apt install -y docker.io
sudo systemctl enable --now docker
sudo docker run -d -p 1881:1881 --name fuxa frangoteam/fuxa:latest
```

Nell'editor FUXA (`http://localhost:1881/editor`) configura la connessione al PLC
come device **Modbus TCP** verso `10.0.2.4:502`, Slave ID 1, polling 1 s. Il
driver Modbus si installa una volta dalla pagina **Plugins**.

**Creazione dei due tag.** Dalla connessione OpenPLC apri la lista dei tag del
device e con il pulsante **+** aggiungi un tag alla volta nella finestra **Tag
Property**:

| Tag     | Register          | Type   | Address offset |
|---------|-------------------|--------|----------------|
| pompa   | Coil Status       | Bool   | `1`            |
| livello | Holding Registers | Int16  | `1`            |

> **Nota off-by-one:** nella finestra Tag Property l'**Address offset parte da 1,
> non da 0**. Quindi il coil 0 e l'holding register 0 del PLC si inseriscono qui
> come `1`. Se i valori non si leggono, è quasi sempre questo: prova `1` oppure `0`.

**Schermata operatore.** Nell'editor:

1. **Interruttore (pompa)** — trascina uno **Switch** dal pannello Controls.
   Selezionalo → **Property** (sotto Interactivity) → imposta **Tag** su OpenPLC →
   `pompa`, con Off Value `0` e On Value `1`.
2. **Indicatore (livello)** — trascina un elemento di output numerico. In
   **Property** (Output settings), sulla riga **Value** clicca l'icona a catena e
   seleziona OpenPLC → `livello`.

Salva il progetto e passa al runtime (**Play**). Accendendo l'interruttore il
livello sale, spegnendolo scende: la catena PLC–HMI funziona end-to-end.

![Schermata operatore FUXA in runtime: l'interruttore della pompa e il livello del serbatoio](docs/images/fuxa-hmi.png)

---

## Fase 3 — Analisi del traffico

Avvia Wireshark su Kali e applica il filtro `modbus`:

```bash
sudo wireshark
```

`10.0.2.7` (HMI) interroga `10.0.2.4` (PLC) una volta al secondo. Ogni scambio è
una coppia **Query** + **Response**:

- `Func 3 — Read Holding Registers`: l'HMI legge il livello.
- `Func 1 — Read Coils`: l'HMI legge lo stato della pompa.

Isola il comando di scrittura con:

```
modbus.func_code == 5
```

Premendo l'interruttore in FUXA compare un **Write Single Coil (Func 5)**.
Espandendo il livello Modbus si leggono i campi in chiaro:

- **Function Code**: 5 (Write Single Coil) — il tipo di operazione.
- **Reference Number**: 0 — quale coil (la pompa).
- **Data**: `ff00` = ON, `0000` = OFF — il valore comandato.

Tre campi bastano per capire qualunque comando Modbus: cosa fa, su quale
indirizzo, con quale valore. Nessuna autenticazione, nessuna cifratura.

![Wireshark decodifica un Write Single Coil: Function Code 5, Reference Number 0, Data ff00 — il comando pompa-ON in chiaro](docs/images/wireshark-write-coil.png)

---

## Fase 4 — Attacco non autenticato

Comando del PLC direttamente da Kali, scavalcando l'HMI
([`src/attack.py`](src/attack.py)):

```bash
pip install pymodbus --break-system-packages
python3 src/attack.py
```

Lo script accende la pompa, legge il livello mentre sale, poi la spegne. Il
risultato è visibile su tre fronti:

- **Terminale Kali** — lo script scrive il coil e legge il livello.
- **FUXA** — l'interruttore dell'operatore cambia stato "da solo".
- **Wireshark** — compaiono i `Write Single Coil` dello script, con `Data:
  ff00`/`0000`, identici a quelli dell'HMI.

Il PLC esegue il comando dell'attaccante come quello dell'operatore, perché non
ha modo di distinguerli.

![attack.py in esecuzione su Kali: scrive il coil 0 ON, legge il livello che sale, poi OFF](docs/images/attack-terminal.png)

---

## Fase 5 — False Data Injection (capitolo 2)

Comandare l'impianto è solo metà del pericolo. L'attacco più insidioso è
ingannare l'operatore su cosa stia davvero facendo il processo. L'operatore
sorveglia il livello tramite l'holding register 0, quindi l'attaccante inchioda
quel registro a un valore falso e rassicurante mentre la pompa è realmente
accesa. Il serbatoio si starebbe riempiendo verso l'overflow, ma l'HMI mostra un
livello stabile e innocuo. La sala di controllo è cieca. È il pattern di
inganno dell'HMI al cuore di attacchi come Stuxnet
([`src/false_data_injection.py`](src/false_data_injection.py)):

```bash
python3 src/false_data_injection.py
```

**Sottigliezza tecnica (e perché conta):** il PLC ricalcola il livello ad ogni
ciclo di scansione (~100 ms), quindi una singola scrittura viene subito
sovrascritta. Per tenere il valore falso l'attaccante lo re-inietta in un loop
serrato, più veloce della scansione — quel loop *è* la tecnica. Scrivere un
registro usa la Modbus **Function Code 6 (Write Single Register)**, diversa dalla
Func 5 del coil.

Cosa osservi:

- **FUXA** — il livello si blocca sul valore falso (`200`) mentre la pompa gira;
  l'operatore vede una lettura calma e sicura, scollegata dalla realtà.
- **Wireshark** (filtro `modbus.func_code == 6`) — un flusso fitto di pacchetti
  Write Single Register con il valore `200` (`0x00C8`).

![False data injection: FUXA mostra un livello falso e fermo a 200 (sinistra) mentre Wireshark cattura il flusso di pacchetti Write Single Register (destra)](docs/images/fdi-injection.png)

![Wireshark decodifica un Write Single Register: Function Code 6, Register 0 = 200 — il livello falso iniettato](docs/images/fdi-wireshark.png)

La lezione: quando l'operatore sorveglia un valore controllato dall'attaccante,
l'HMI diventa un rischio invece di una garanzia.

---

## Fase 6 — Detection (capitolo 3)

Attaccare è solo metà del lavoro. Per un ruolo OT, il valore vero è saper
**rilevare** l'attacco. Questa fase aggiunge un IDS **Suricata** con regole
Modbus personalizzate che scattano esattamente sugli attacchi visti sopra
([`detection/ot-modbus.rules`](detection/ot-modbus.rules)).

**Logica di detection.** In questo lab l'HMI legittima *legge* il registro del
livello (Func 3) e *scrive* il coil della pompa (Func 5) su azione
dell'operatore — non **scrive mai** un registro. Questo dà due segnali puliti:

- Qualsiasi **Write Single/Multiple Register (Func 6 / 16)** → false data injection.
- Un **flusso di Write Single Coil (Func 5)** → comando scriptato (diverso dal
  click occasionale dell'operatore), colto con una soglia di frequenza.

**Matching a livello di byte.** Le regole matchano il payload TCP grezzo invece
di affidarsi al parser Modbus: il **Function Code sta al byte 7** di ogni
richiesta (dopo l'header MBAP). Questo le rende portabili su qualsiasi build di
Suricata e mostra il protocollo a livello di byte.

Avvia Suricata sull'interfaccia del lab con le regole personalizzate:

```bash
sudo suricata -i eth0 -S detection/ot-modbus.rules -l /var/log/suricata
tail -f /var/log/suricata/fast.log
```

Poi lancia gli attacchi e guarda scattare gli alert:

- `src/false_data_injection.py` → **False Data Injection (Write Single Register)**
- `src/command_flood.py` → **Write Single Coil burst (scripted command)**
- `src/attack.py` → **Write Single Coil observed**

![False data injection rilevata: false_data_injection.py a sinistra, Suricata che genera un flusso di alert Write Single Register a destra](docs/images/detection-combo.png)

![Command flooding rilevato: command_flood.py a sinistra, Suricata che genera l'alert Write Single Coil burst a destra](docs/images/command-flood-detection.png)

Questo chiude il cerchio: **attacco → rilevamento**. Lo stesso lab che dimostra
l'insicurezza di Modbus mostra anche come un difensore ne ottiene visibilità.

---

## Vulnerabilità dimostrate

- **Nessuna autenticazione** — il PLC esegue qualsiasi comando sulla porta 502.
- **Nessuna cifratura** — comandi e misure viaggiano in chiaro.
- **Nessuna integrità** — il PLC non distingue un comando legittimo da uno iniettato.
- **Esposizione del processo fisico** — un singolo pacchetto non autenticato può
  alterare lo stato di un attuatore reale.

Le contromisure reali stanno *attorno* al protocollo: segmentazione IT/OT
(modello Purdue), firewall industriali, monitoraggio passivo ICS, e varianti
sicure come Modbus/TCP Security con TLS.

---

## Competenze dimostrate

- **Sicurezza OT/ICS** — catena PLC–HMI, modello master/slave, debolezze di Modbus.
- **Protocolli industriali** — lettura di Modbus TCP a livello di pacchetto.
- **Analisi del traffico** — cattura e filtri in Wireshark.
- **Offensive security per l'OT** — comandi non autenticati con Python/pymodbus.
- **Detection engineering** — IDS Suricata con regole Modbus personalizzate a livello di byte.
- **Costruzione di laboratori** — ambiente virtualizzato isolato (VirtualBox, Linux, Docker).
- **Automazione e scripting** — Python, Structured Text (IEC 61131-3).

---

## Roadmap

- [x] **False data injection** — valori falsi scritti nel registro `livello` per ingannare l'HMI.
- [x] **Detection** — IDS Suricata con regole Modbus personalizzate che rilevano gli attacchi.
- [ ] **Replay attack** — rimandare un pacchetto catturato con `tcpreplay`/Scapy.
- [ ] **Enumeration** — mappare un PLC leggendone tutti i registri.
- [ ] **Realismo** — secondo PLC, protocollo Siemens S7, o GRFICSv2.
- [ ] **Difesa** — segmentazione di rete con pfSense.

---

**Gaetano Saporiti** — Offensive Security · OT/ICS
