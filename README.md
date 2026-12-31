# OT/ICS Security Lab — Modbus: PLC, HMI & Unauthenticated Attack

> A hands-on OT/ICS lab built from scratch to demonstrate the structural
> insecurity of the Modbus protocol: a PLC controlling a physical process,
> an HMI supervising it, live traffic analysis, and an unauthenticated
> attack that commands the plant while bypassing the operator.

**Author:** Gaetano Saporiti · **Stack:** 100% open source · **Environment:** isolated VirtualBox lab

🇮🇹 Versione italiana: [README.it.md](README.it.md)

---

## ⚠️ Disclaimer

This project runs entirely in an **isolated, virtualized lab** and is intended
for **educational and defensive research purposes only**. Do not use these
techniques against systems you do not own or are not authorized to test.
Attacking real industrial control systems is illegal and dangerous.

---

## Table of contents

1. [Overview](#overview)
2. [Architecture](#architecture)
3. [Tech stack](#tech-stack)
4. [Phase 1 — Building the PLC](#phase-1--building-the-plc)
5. [Phase 2 — HMI & supervision](#phase-2--hmi--supervision)
6. [Phase 3 — Traffic analysis](#phase-3--traffic-analysis)
7. [Phase 4 — Unauthenticated attack](#phase-4--unauthenticated-attack)
8. [Security findings](#security-findings)
9. [Skills demonstrated](#skills-demonstrated)
10. [Roadmap](#roadmap)

---

## Overview

In industrial environments (OT, Operational Technology), PLCs control physical
machinery while HMIs let operators supervise them. Many of these systems speak
protocols designed decades ago for isolated, trusted networks — not for
security. Modbus is the most widespread example.

The goal of this lab was to go from theory to practice: not to read that
"Modbus is insecure", but to **prove it** by building the plant and attacking it.

The simulated process is deliberately simple but realistic: a **tank with a
pump**. When the pump is ON the level rises; when it is OFF it drains. This
makes the effect of every command — legitimate or malicious — immediately
visible.

Three things are demonstrated end-to-end:

- **Build** — a working PLC (OpenPLC) running process logic, plus an HMI/SCADA
  (FUXA) that commands it over Modbus TCP.
- **Analyze** — capturing and interpreting Modbus traffic with Wireshark at the
  packet level (function codes, coils, registers, query/response).
- **Attack** — commanding the PLC directly from an attacker machine (Kali) with
  a Python script, bypassing the HMI entirely.

---

## Architecture

```
  ┌─────────────────────────────┐              ┌─────────────────────────────┐
  │  Kali Linux — 10.0.2.7      │              │  Ubuntu Server — 10.0.2.4   │
  │  Attacker + HMI workstation │              │  OpenPLC — PLC runtime      │
  │                             │  Modbus TCP  │  Tank logic (Structured Text)│
  │  • FUXA   (HMI/SCADA)       │◄────:502────►│  Modbus server :502          │
  │  • Wireshark (analysis)     │  cleartext,  │                             │
  │  • pymodbus  (attack)       │  no auth     │        │                    │
  └─────────────────────────────┘              │        ▼                    │
                                               │  Process: tank + pump       │
                                               └─────────────────────────────┘
```

Two VMs on an isolated VirtualBox NAT network. The only link between them is
Modbus TCP on port 502 — with **no authentication and no encryption**. That is
where the weakness exploited in this lab lives.

![The lab in action: FUXA HMI on the left, Wireshark capturing the unauthenticated Write Single Coil (ff00) on the right](docs/images/fuxa-wireshark-write-coil.png)

---

## Tech stack

| Component            | Software                        | Role                                      |
|----------------------|---------------------------------|-------------------------------------------|
| Virtualization       | VirtualBox                      | Two VMs on an isolated NAT network        |
| PLC                  | OpenPLC v3                      | Runs process logic, exposes Modbus server |
| Control logic        | Structured Text (IEC 61131-3)   | Tank/pump program                         |
| HMI / SCADA          | FUXA                            | Operator supervision and control          |
| Traffic analysis     | Wireshark                       | Capture and decode Modbus packets         |
| Attack               | Python + pymodbus               | Direct PLC command over Modbus            |
| Attacker OS          | Kali Linux                      | Offensive workstation                     |
| PLC host OS          | Ubuntu Server 24.04 LTS         | OpenPLC runtime host                       |

---

## Phase 1 — Building the PLC

Install OpenPLC on the Ubuntu VM (compiles the runtime and registers a systemd
service):

```bash
sudo apt update && sudo apt install -y git
git clone https://github.com/thiagoralves/OpenPLC_v3.git
cd OpenPLC_v3
./install.sh linux
```

The web UI answers on port `8080` (default creds `openplc`/`openplc`). In
**Settings**, make sure the **Modbus Server** is enabled on port `502` — this is
what exposes the PLC variables on the network.

The process is described in a **Structured Text** program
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

The two variables are the points the HMI (and later the attacker) reads and
writes over Modbus:

- `pompa` — a **coil** (`%QX0.0`), on/off bit: the actuator.
- `livello` — a **holding register** (`%QW0`), integer 0–1000: the process value.

Upload the program in the web UI, compile it, and start it with **Start PLC**.

---

## Phase 2 — HMI & supervision

Install FUXA (the HMI/SCADA) as a Docker container on Kali:

```bash
sudo apt install -y docker.io
sudo systemctl enable --now docker
sudo docker run -d -p 1881:1881 --name fuxa frangoteam/fuxa:latest
```

In the FUXA editor (`http://localhost:1881/editor`), configure the connection to
the PLC as a **Modbus TCP** device pointing at `10.0.2.4:502`, Slave ID 1,
polling 1 s. The Modbus driver is installed once from the **Plugins** page.

**Create the two tags.** From the OpenPLC connection, open the device tag list
and use the **+** button to add one tag at a time in the **Tag Property** window:

| Tag     | Register          | Type   | Address offset |
|---------|-------------------|--------|----------------|
| pompa   | Coil Status       | Bool   | `1`            |
| livello | Holding Registers | Int16  | `1`            |

> **Off-by-one note:** in the Tag Property window the **Address offset starts at
> 1, not 0**. So PLC coil 0 and holding register 0 are entered here as `1`. If
> values don't read, this is almost always the cause — try `1` or `0`.

**Build the operator screen.** In the editor:

1. **Switch (pump)** — drag a **Switch** from the Controls panel onto the canvas.
   Select it → **Property** (under Interactivity) → set **Tag** to OpenPLC →
   `pompa`, with Off Value `0` and On Value `1`.
2. **Indicator (level)** — drag a numeric output element. In **Property** (Output
   settings), on the **Value** row click the link icon and select OpenPLC →
   `livello`.

Save the project and switch to runtime (**Play**). Toggling the switch makes the
level rise and fall: the PLC–HMI chain works end-to-end. Every toggle generates a
Modbus command — exactly what we analyze and then replicate.

![FUXA operator screen in runtime: the pump switch and the live tank level](docs/images/fuxa-hmi.png)

---

## Phase 3 — Traffic analysis

Start Wireshark on Kali and apply the `modbus` display filter:

```bash
sudo wireshark
```

`10.0.2.7` (HMI) polls `10.0.2.4` (PLC) once per second. Each exchange is a
**Query** (master) + **Response** (PLC) pair:

- `Func 3 — Read Holding Registers`: the HMI reads the level.
- `Func 1 — Read Coils`: the HMI reads the pump state.

Isolate the write command with:

```
modbus.func_code == 5
```

Toggling the switch in FUXA produces a **Write Single Coil (Func 5)**. Expanding
the Modbus layer shows the fields in cleartext:

- **Function Code**: 5 (Write Single Coil) — the operation type.
- **Reference Number**: 0 — which coil (the pump).
- **Data**: `ff00` = ON, `0000` = OFF — the commanded value.

Three fields are enough to understand any Modbus command: what it does, on which
address, with which value. No authentication, no encryption — anyone on the
network can read *and* replay these packets.

![Wireshark decoding a Write Single Coil: Function Code 5, Reference Number 0, Data ff00 — the pump-ON command in cleartext](docs/images/wireshark-write-coil.png)

---

## Phase 4 — Unauthenticated attack

Command the PLC directly from Kali, bypassing the HMI entirely
([`src/attack.py`](src/attack.py)):

```bash
pip install pymodbus --break-system-packages
python3 src/attack.py
```

The script turns the pump ON, reads the level as it rises, then turns it OFF.
The result is visible on three fronts at once:

- **Kali terminal** — the script writes the coil and reads the rising level.
- **FUXA** — the operator's switch changes state "on its own" and the level
  moves, without anyone touching the HMI.
- **Wireshark** — the script's `Write Single Coil` packets appear, with
  `Data: ff00`/`0000`, **identical** to the legitimate HMI's.

The PLC executes the attacker's command exactly like the operator's, because it
has no way to tell them apart.

![attack.py running on Kali: writing coil 0 ON, reading the rising tank level, then OFF](docs/images/attack-terminal.png)

---

## Phase 5 — False Data Injection (chapter 2)

Commanding the plant is only half the danger. The more insidious attack is
deceiving the operator about what the process is really doing. The operator
monitors the tank level through holding register 0 — so the attacker pins that
register to a fake, reassuring value while the pump is actually running. The
tank would really be filling toward overflow, but the HMI shows a stable,
safe-looking level. The control room is blind. This is the HMI-deception
pattern at the core of attacks like Stuxnet
([`src/false_data_injection.py`](src/false_data_injection.py)):

```bash
python3 src/false_data_injection.py
```

**Technical nuance (and why it matters):** the PLC recomputes the level every
scan cycle (~100 ms), so a single write is immediately overwritten. To hold the
fake value the attacker re-injects it in a tight loop, faster than the scan —
that loop *is* the technique. Writing a register uses Modbus **Function Code 6
(Write Single Register)**, distinct from the coil's Func 5.

What you observe:

- **FUXA** — the level freezes at the fake value (`200`) while the pump runs; the
  operator sees a calm, safe reading disconnected from reality.
- **Wireshark** (filter `modbus.func_code == 6`) — a dense stream of Write Single
  Register packets carrying `200` (`0x00C8`).

![False data injection: FUXA shows a frozen fake level of 200 (left) while Wireshark captures the stream of Write Single Register packets (right)](docs/images/fdi-injection.png)

![Wireshark decoding a Write Single Register: Function Code 6, Register 0 = 200 — the injected fake level](docs/images/fdi-wireshark.png)

The lesson: when the operator monitors a value the attacker controls, the HMI
becomes a liability instead of a safeguard.

---

## Phase 6 — Detection (chapter 3)

Attacking is only half the job. For an OT role, the real value is being able to
**detect** the attack. This phase adds a **Suricata** IDS with custom Modbus
rules that fire on the exact attacks demonstrated above
([`detection/ot-modbus.rules`](detection/ot-modbus.rules)).

**Detection logic.** In this lab the legitimate HMI only *reads* the level
register (Func 3) and *writes* the pump coil (Func 5) on operator action — it
**never writes a register**. That gives two clean signals:

- Any **Write Single/Multiple Register (Func 6 / 16)** → false data injection.
- A **burst of Write Single Coil (Func 5)** → scripted command (vs. an
  occasional operator toggle), caught with a rate threshold.

**Byte-level matching.** The rules match the raw TCP payload instead of relying
on the Modbus app-layer parser: the Modbus **Function Code sits at byte 7** of
every request (after the MBAP header). This keeps the rules portable across
Suricata builds and shows the protocol at the byte level.

Run Suricata on the lab interface with the custom rules:

```bash
sudo suricata -i eth0 -S detection/ot-modbus.rules -l /var/log/suricata
tail -f /var/log/suricata/fast.log
```

Then launch the attacks and watch the alerts fire:

- `src/false_data_injection.py` → **False Data Injection (Write Single Register)**
- `src/command_flood.py` → **Write Single Coil burst (scripted command)**
- `src/attack.py` → **Write Single Coil observed**

![False data injection detected: false_data_injection.py on the left, Suricata firing a stream of Write Single Register alerts on the right](docs/images/detection-combo.png)

![Command flooding detected: command_flood.py on the left, Suricata firing the Write Single Coil burst alert on the right](docs/images/command-flood-detection.png)

This closes the loop: **attack → detection**. The same lab that proves Modbus is
insecure also shows how a defender gains visibility over it.

---

## Phase 7 — Replay attack (chapter 4)

The previous attacks crafted Modbus commands from scratch. A replay attack is
simpler and, in some ways, more alarming: the attacker does not need to
understand the protocol at all. Sniffing the wire is enough to **capture** a
legitimate command and **resend the same bytes** later. Modbus/TCP has no
authentication, no session, and no anti-replay protection, so the PLC accepts
the replayed command exactly like the original
([`src/replay_attack.py`](src/replay_attack.py)).

Capture a legitimate pump command with `tcpdump` while the operator toggles the
switch in FUXA:

```bash
sudo tcpdump -i eth0 'tcp port 502' -w capture.pcap
```

Then replay the captured write frames against the PLC:

```bash
python3 src/replay_attack.py capture.pcap --repeat 20 --delay 0.3
```

The script reads the pcap, extracts every Modbus write frame sent to port 502
(Func 5/6/15/16), and resends the raw application bytes over a **fresh TCP
connection** — rewriting only the 2-byte MBAP Transaction Identifier. The pump
toggles in FUXA with nobody touching the HMI: the operator's own command,
recorded and played back by an attacker.

**Why not plain `tcpreplay`?** A layer-2 replay would resend the stale TCP
handshake too, and the PLC rejects packets with outdated sequence numbers.
Replaying a protocol that runs over TCP means replaying the **application
payload** over a new connection — which is exactly what the script does.

**What the capture shows.** Filtering the pcap with `modbus.func_code == 5`
reveals the captured writes alternating `Data: ff00` (coil ON) and `Data: 0000`
(coil OFF) — the operator's ON/OFF toggles. Wireshark lists both queries and
responses; only the queries to port 502 are real commands, and those are what
the script replays.

![Replay in action: replay_attack.py resending the captured Write Single Coil frames (right) while the pump switches ON in FUXA with nobody at the HMI (left)](docs/images/replay-combo.png)

![Wireshark decoding a captured frame: Write Single Coil (Func 5), Data ff00 — the pump-ON command the attacker replays byte-for-byte](docs/images/replay-wireshark.png)

The lesson: without session authentication or anti-replay, simply recording and
resending traffic is a working attack. This is why OT defenses rely on network
controls and monitoring rather than on the protocol itself.

---

## Security findings

The lab highlights the structural weaknesses of Modbus — the same ones that make
OT security critical in the real world:

- **No authentication** — the PLC executes any command arriving on port 502.
- **No encryption** — commands and measurements travel in cleartext.
- **No integrity** — the PLC cannot tell a legitimate command from an injected one.
- **Physical process exposure** — a single unauthenticated packet can change the
  state of a real actuator (here a pump; in the field, valves, motors, breakers).

Real-world countermeasures live *around* the protocol, not inside it: IT/OT
network segmentation (Purdue model), industrial firewalls, passive ICS traffic
monitoring, and secure variants such as Modbus/TCP Security with TLS.

---

## Skills demonstrated

- **OT/ICS security** — PLC–HMI control chain, master/slave model, Modbus weaknesses.
- **Industrial protocols** — reading Modbus TCP at the packet level.
- **Traffic analysis** — Wireshark capture and protocol/function filtering.
- **Offensive security for OT** — unauthenticated PLC commands with Python/pymodbus.
- **Detection engineering** — Suricata IDS with custom byte-level Modbus rules.
- **Lab engineering** — isolated virtualized environment with VirtualBox, Linux, Docker.
- **Automation & scripting** — Python, PLC programming in Structured Text (IEC 61131-3).

---

## Roadmap

Chapters for this repo:

- [x] **False data injection** — fake values written into the `livello` register
  to deceive what the operator sees on the HMI.
- [x] **Detection** — Suricata IDS with custom Modbus rules that catch the
  attacks above.
- [x] **Replay attack** — resend a captured packet with `tcpreplay`/Scapy instead
  of regenerating it.
- [ ] **Register enumeration** — map an unknown PLC by reading all registers.
- [ ] **Realism** — add a second PLC, the Siemens S7 protocol, or replace the
  simulator with GRFICSv2.
- [ ] **Defense** — network segmentation with pfSense.

---

**Gaetano Saporiti** — Offensive Security · OT/ICS
