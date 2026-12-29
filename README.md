<p align="center"><img src="images/icon.png" width="120" alt="Aether's face"></p>

<h1 align="center">Aether</h1>

<p align="center">Show it to Aether, and it won't let you forget.</p>

Aether is a small robot that sits on your Windows desktop. Snip part of your screen or drop in a file, and Aether sums it
up, finds the dates and reminds you.

![A summary of a notice, with three dates and a Remind me button for each](images/summary.png)

| Start here | Get reminded |
| --- | --- |
| ![The start card, with buttons to choose a file or snip the screen](images/start.png) | ![A reminder with Done and Later buttons](images/reminder.png) |

## What it can do

- **Read your screen:** press **Alt + Shift + S** and select an area.
- **Read files:** drop a PDF, Word document, text file or picture on Aether. Then ask questions about it.
- **Remind you:** click **Remind me** beside a date, or type `remind me tomorrow at 5 pm to call the dentist`.
- **Find and open things:** type `open notepad`, `find my resume` or `search youtube for python tutorials`.

Press **Alt + Shift + Q** or click Aether to open the start card.

## How it works

![You show or ask, the PC reads the text, Groq finds the dates or picks an action, the code checks it, and you click](images/how-it-works.svg)

Every date is compared with the original text. If it isn't really there, Aether leaves it out.

| Folder | What is in it |
| --- | --- |
| `main.py` | Startup, and the code that connects everything |
| `brain/` | Understands requests and documents |
| `tasks/` | Files, apps, reminders, summaries and web searches |
| `ui/` | The robot, the cards, settings and the screen snip |
| `memory/` | The SQLite database |
| `utils/` | Text recognition, encryption, shortcuts and startup |

Built with Python, PyQt5, SQLite, OpenCV and the Windows APIs.

## Run it

You need Windows 10 or 11, Python 3.13 and a free [Groq API key](https://console.groq.com/keys).

```
python -m pip install -r requirements.txt
python main.py
```

Click Aether, open Settings from the three dots, and paste your key under **API key**.

To build the app, run `python build.py`. For the installer, open `setup.iss` in [Inno Setup 6](https://jrsoftware.org/isinfo.php).

## Privacy

- **Files:** the text of a file goes to Groq as soon as you drop it. The file itself stays on your PC.
- **Snips:** the text stays on your PC until you click **Summarize**.
- **Requests:** what you type goes to Groq, except simple ones such as "open notepad". Lists of your files and apps are never sent.
- **Saved data:** your key, history and reminder texts are encrypted on your PC with Windows DPAPI. Dates and request types are not.

## License

[MIT](LICENSE)
