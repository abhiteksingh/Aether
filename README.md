<p align="center"><img src="images/icon.png" width="120" alt="Aether's face"></p>

<h1 align="center">Aether</h1>

<p align="center">Show it to Aether, and it reminds you in time.</p>

Aether is a small robot that sits on your Windows desktop. Snip part of your screen or drop in a file, and Aether sums it
up, finds the dates and reminds you.

![A summary of a notice with three dates, one of them saved as a reminder](images/summary.png)

| Start here | Get reminded |
| --- | --- |
| ![The start card, with buttons to choose a file or snip the screen](images/start.png) | ![A reminder with Done and Later buttons](images/reminder.png) |

## What it can do

- **Read your screen:** press **Alt + Shift + S** and select an area. Then copy the text or click **Summarize**.
- **Read files:** drop a PDF, DOCX, TXT or picture on Aether. Then ask questions about it.
- **Remind you:** click **Remind me** beside a date, or type `remind me tomorrow at 5 pm to call the dentist` and click **Save**.
- **Find and open things:** type `open notepad`, `find my resume` or `search youtube for python tutorials`.

Press **Alt + Shift + Q** or click Aether to open the start card. Reminders show while Aether is running. Any you miss come up the next time it starts.

For long files, Aether reads about the first 15,000 characters. If a PDF has no text to read, snip the page instead.

## How it works

![You show or ask, the PC reads the text, Groq finds the dates or picks an action, the code checks it, and you click](images/how-it-works.svg)

Aether checks that the date in each reminder row is really in the original text, and leaves it out if it isn't. Read the
quoted sentence before you save a reminder.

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

Download or clone this project, open PowerShell in its folder and run:

```
python -m pip install -r requirements.txt
python main.py
```

Click Aether, open Settings from the three dots, and paste your key under **API key** and click **Save**.

To build the app, close Aether and run `python build.py`. It installs PyInstaller if needed and replaces the `build` and `dist`
folders. For the installer, open `setup.iss` in the latest [Inno Setup](https://jrsoftware.org/isinfo.php) and click **Compile**.

## Privacy

- **Files:** the text of a file goes to Groq as soon as you drop or choose it, and again with each question you ask about it. The file itself stays on your PC.
- **Snips:** the text stays on your PC until you click **Summarize**.
- **Requests:** what you type goes to Groq, except simple ones such as "open notepad". Lists of your files and apps are never sent.
- **Saved data:** your key, history and reminder texts are encrypted on your PC with Windows DPAPI. Dates and request types are not.
- **Web searches:** they go to Google, YouTube or Amazon when you click **Search**.

## License

[MIT](LICENSE)
