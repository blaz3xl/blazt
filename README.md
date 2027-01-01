# blazt

[En español](README.es.md)

A light terminal that keeps all your Claude Code, Codex and OpenCode chats in one window, with a guardian that stops their tests from freezing your computer.

![blazt with two chats open. On the left, the machine, the quota, the chats and the running tests; on the right, the chat on screen.](docs/blazt.en.png)

- **All your chats side by side.** See which one is working, which one is asking you something and which one is done. Closing the window stops nothing.
- **A memory guardian.** The tests, builds and browsers your agents launch wait their turn, pause when memory runs low and stop before the computer freezes. The agent is told why, so it does not just try again.
- **Your Claude quota in sight.** How much of the 5 hours and of the week is gone, and how long until it refills. If the limit cuts your chats off, blazt asks you whether they should carry on.
- **Telegram, if you want it.** Alerts only, or the whole conversation, with one thread per chat.
- **Light.** A panel on top of tmux and a guardian in C that takes under 3 MB.

## Install

**This is the Windows 11 edition**, in the `windows` branch. The Linux one is in [`main`](https://github.com/blaz3xl/blazt/tree/main).

It needs no administrator rights and nothing is compiled. It brings its own tools (tmux, Python and the window) in a portable MSYS2, about 400 MB. In PowerShell, with [Git](https://git-scm.com/download/win) installed:

    curl.exe -LO https://github.com/msys2/msys2-installer/releases/download/2026-12-16/msys2-base-x86_64-20261216.sfx.exe
    .\msys2-base-x86_64-20261216.sfx.exe -y "-o$env:LOCALAPPDATA\blazt"
    & "$env:LOCALAPPDATA\blazt\msys64\usr\bin\bash.exe" -lc "pacman -Sy --needed --noconfirm python && pacman -U --noconfirm https://repo.msys2.org/msys/x86_64/tmux-3.8.a-1-x86_64.pkg.tar.zst"
    git clone -b windows https://github.com/blaz3xl/blazt blazt-windows
    cd blazt-windows
    .\instalar.cmd

The version of tmux is fixed on purpose: Smart App Control blocks programs that are only a few days old.

Then open **blazt** from the desktop, or type `blazt` in a new terminal if `%USERPROFILE%\.local\bin` is in your PATH.

Everything goes to `%LOCALAPPDATA%\blazt`, and the settings of Claude Code, Codex and OpenCode are not touched. `blazt uninstall` removes it. So far it has only been tested on one computer, with Windows 11 Home.

The rest of this page was written for Linux. What works differently here (the guardian, the power modes, temperature, Docker, `sistema/`, updating and testing) is in [WINDOWS.md](WINDOWS.md), in Spanish.

## Everyday use

Type `blazt` in a terminal. On the left are the machine, the quota, the chats and the tests; on the right, the open chat. After a restart, the chats that were open show up as asleep and resume when you click them.

| Key | What it does |
|---|---|
| F12 | switches between the list and the chat |
| 1-9 | opens that chat |
| n / h | new chat / earlier conversations |
| d | puts the chat to sleep: closes it and frees its memory; it resumes the same |
| c | tells it to carry on: resumes a sleeping one, writes to one that is out of quota |
| r | says “Continue” at a set time, to the chats you pick |
| u | checks the quota now |
| t | Telegram: off, alerts only or full conversations |
| e | the computer's power profile: saver, balanced or performance |
| i | language: English or Spanish |
| x | closes it and removes it from the list |
| p / k | on a test: pause or resume it / stop it and explain it to the agent |
| ? / q | help / quit (everything keeps running) |

Right-click shows the options for whatever is under the pointer: a chat, a test or the open conversation (paste, open a link, sleep, close…). For a new chat you pick a recent folder, browse for one in a window or type its path.

At the top, CPU has one small bar per thread; the two threads of a core sit together in the same shade. Next to it are the average use, the graphics use and the temperature.

From any terminal:

    blazt status                      processor, memory, quota and running tests
    blazt continue [time] [chats]     says “Continue” to the stopped chats, now or at that time
    blazt telegram [off|alerts|all]   how the Telegram button is set | change it
    blazt events                      what the guardian has been doing
    blazt chats | history             open and sleeping chats | earlier conversations
    blazt open <number or text>       opens a chat right here
    blazt run [--mem MB] -- command   runs something heavy when its turn comes
    blazt power [profile]             which power profile is on | change it
    blazt language [es|en]            which language it is in | change it
    blazt check                       checks that everything is connected

Everything comes in English or Spanish: the panel, the menus, the notices and what the guardian tells the agents. It starts in the system's language; change it in Help, by right-clicking the panel or with `blazt language`, without closing any chat. Commands work under their name in either language.

The power profile is the one in the desktop settings (`power-profiles-daemon`); if the computer has none, it does not show up. Linux only lets whoever is sitting in front change it: over a remote desktop, the first time blazt offers to give that permission with your password. It is only for your user and only for that, and `sudo rm /etc/polkit-1/rules.d/50-blazt-energia.rules` removes it.

## The quota

`5 h 68% (↻ 4h 15m)` means that 68% of the 5 hours is gone and that they refill in 4 hours and 15 minutes. blazt gets it from Claude Code's own `/usage` screen: it opens it out of sight for a few seconds, every half hour while some chat is working. That uses no quota, and blazt neither reads nor stores your credentials.

When the limit cuts a chat off, Claude Code resumes it by itself once the quota is back. It does not if you have logged in again in the meantime, or if there is more than a day to go. For those chats:

- blazt asks whether they should carry on. **Yes** says “Continue” to them, and nothing else, which is what uses the least.
- After a **No** there is still a **Continue all** button, which only writes to the ones still stopped.
- **At a set time…** lets you pick which chats and when: once the quota is back, in a while or at the time you type.

It never writes to a chat that is already working, has something half typed or is waiting for you to answer a permission. If it cannot tell whether there is quota, it tries one chat and, if the limit stops it again, leaves the others alone.

## Telegram

The “Telegram” button says “set up” until you connect a bot of your own. You can do it yourself in three steps, in a window, or let a Claude chat guide you, which uses tokens. The bot's key is typed in that window and is kept in `~/.config/blazt/telegram.clave`, which only your user can read.

Once connected, it has three positions:

- **Off:** everything here, nothing on Telegram.
- **Alerts only:** when a chat finishes, asks you something or runs out of quota, you get “Check the computer” and which one it is.
- **Full conversation:** the chats write to you on Telegram and not here. Each one has its own thread, and blazt types what you answer there into that chat, ending in “(via Telegram)”. It adds a 👍 once it has arrived; if it has not, it says why.

Only text goes through Telegram. Permissions are still given on the computer, and so is anything starting with `/` or `!`. Whoever has your Telegram can give orders to your chats.

blazt does not forward what the chats say, which could carry private data: on its own it only sends the folder and the title of the chat. The rest is written by each agent with `blazt telegram send "text"`, which only sends it in full conversation. For them to do it, tell them in your `CLAUDE.md` or `AGENTS.md`; `blazt telegram guide` has a text ready.

If you would rather keep the key somewhere else, replace `~/.config/blazt/telegram` with your own script. It gets a Telegram method as its argument and the fields through its input, ready for `curl -K -`, and returns your chat number on the first line and the answer after it. Only one program can listen to a bot, so give blazt one of its own.

## What the guardian does

Every command an agent runs goes through it, also in chats opened outside `blazt`. Light ones run without waiting. Heavy ones (tests, builds, browsers…):

1. **Wait their turn.** Two at a time, and they only start if there is memory left. One that has been idle for a minute or running for half an hour no longer holds a place. The agent sees who is ahead and how long it usually takes.
2. **Are paused** if memory drops too low, the last one to arrive first, and resume by themselves.
3. **Are stopped** if that is still not enough. The agent gets the reason, how much memory it was using and what to do: split the test or lower the parallelism, not repeat it as it is.

All together they never use more than 55% of the memory. At the limit it can also cut off a Docker container over 600 MB, unless it has a cap of its own of up to 3 GB or you protect it.

The settings are in `~/.config/blazt/blazt.conf`, explained one by one: margins, tests at a time, containers it must never stop (`proteger`), commands it does not recognise well (`regla`) and a program to notify when it stops something (`aviso_cmd`). Afterwards: `systemctl --user restart blaztd`.

To open an agent without the guardian: `BLAZT_OFF=1 claude`.

## Strengthening the system (optional, asks for your password)

    sistema/fortaleza.sh --ver              shows what it would do, touching nothing
    sudo sistema/fortaleza.sh               applies it
    sudo sistema/fortaleza.sh --deshacer    removes it

It adds compressed swap and more on the disk, sized to your memory; that is where what nobody uses ends up. If the computer is choking even so, it closes what uses the most memory. It also protects Chrome Remote Desktop, if you have it. It works right away and never restarts the computer.

## Making it yours

- **Other providers for Claude Code.** If you open it with a function in your `.bashrc` (`claude name`), write each one in `~/.config/blazt/perfiles`, one per line: the name and part of its address. They show up when you open a new chat, and a chat that goes to sleep resumes with its own.
- **Whatever you like.** If `~/.config/blazt/extra.py` exists, blazt loads it: it is plain Python that can add commands, right-click options or lines to the panel. `extra()` in `blaztlib/base.py` says where to hook in, and the `Extra` class in `tests/pruebas_terminal.py` is an example. If it fails, blazt says so and goes on without it.

## Updating and testing

    git pull && make install    closes no chat: only the panel restarts
    make test                   all the tests, without touching what is installed

If the guardian has changed and something is queued or paused, the new one steps in by itself once nothing is.

The code and its comments are in Spanish.

| File | What it is |
|---|---|
| `src/blaztd.c` | the guardian: queue, pauses and stops |
| `src/blazt-sh.c` | what wraps each command of an agent |
| `src/clasifica.h` | decides whether a command is heavy |
| `src/blazt-rescate.c` | last resort; only `fortaleza.sh` installs it |
| `blaztlib/` | the terminal, the chat list, the quota, Telegram and the installer |
| `integra/` | services, default settings and the connection with each agent |

## Licence

[CC BY-NC-ND 4.0](LICENSE). You can use blazt and share it for free, as it is and giving credit to blaz3xl. You can change your own copy, but not share changed versions, and commercial use is not allowed.

blazt is an independent project, with no connection to Anthropic, OpenAI or OpenCode.
