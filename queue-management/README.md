# QueueVision: ML queue management system

A webcam counts the people in a line, a machine-learning model predicts how long a new person would wait, and customers and staff see it live.

**To put it online for other people, see [DEPLOY.md](DEPLOY.md).**

## How to run it (Windows)

### The easy way

1. Open the **ML queue management** folder.
2. Double-click **START-DEMO.bat** to see it with made-up customers, or **START.bat** for normal use.
3. A black window opens. Wait for it to say **Ready**. The first start can take a minute.
4. Your browser opens by itself. If it does not, type the address shown in the black window, normally http://127.0.0.1:8000

Keep the black window open while you use the app. To stop, press **Ctrl+C** in it or close it.

If Windows says it protected your PC, click **More info**, then **Run anyway**.

### In the VS Code terminal

Open the **ML queue management** folder in VS Code, choose **Terminal > New Terminal**, and enter these one at a time:

```powershell
cd queue-management
..\venv\Scripts\python.exe run.py demo
```

Leave out `demo` for normal use. Plain `python run.py` only works if that Python has the packages installed, which is why the full path is used here.

### Admin sign-in

Username `admin`, password `admin123`. For real use, copy `.env.example`, name the copy `.env`, and set your own password in it.

### If it does not start

| What you see | What to do |
|---|---|
| `can't open file ... run.py` | You are in the outer folder. Enter `cd queue-management` first |
| `No module named ...` or `A package is missing` | Start with `START.bat`. It finds or installs the packages |
| `Python was not found` | Install Python from python.org and tick **Add python.exe to PATH** |
| The browser says it cannot connect | Wait until the black window says **Ready**, then refresh |
| The page looks old | Press **Ctrl+F5** |
| Anything else | Open `queue-management\start_log.txt`. The reason is at the bottom |

### Mac or Linux

```bash
cd queue-management
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python run.py demo
```

### Other commands

In the terminal, use these in place of `run.py demo`:

| Command | What it does |
|---|---|
| `run.py train` | Trains and compares all the models on 6,000 simulated customers |
| `run.py test` | Runs the automated tests |
| `run.py server --lan` | Lets phones on the same Wi-Fi open it (needs your own password first) |
| `run.py roi` | Draws camera areas in a separate window |

## What is in it

- **Queues:** live lines, wait times with a likely range, and an alert when a line gets shorter
- **Big screen page:** one queue in large type for a TV at the counter
- **Admin overview:** add people, call the next person, open and close counters, see problems
- **Analytics:** line length over time, busy hours, CSV download
- **Predictions:** predicted against real waits, and how much each method is trusted
- **Camera:** live picture, with waiting and serving areas you can draw
- **Simulation:** realistic made-up customers. It never changes the real history

## How the wait is predicted

Four methods look at the line when someone joins it: the queue formula (people ahead x time per person / open counters), a linear model that updates after every person, a random forest refitted on the last 500 people, and the recent pace of the line.

When that person is served, their real wait is known. Each method is scored on what it said **before** it learns the answer, and the more accurate ones get more weight. What was learned is saved in the database.

## Real people only

The camera ignores people shown in photos and on screens:

1. Anyone whose outline is inside a detected phone, laptop, TV or book is ignored.
2. A photo moves as one flat piece, even when it is waved. A body bends and sways. Nobody is counted until they move like a body, so a real person can take a few seconds to be counted, and longer if they stand very still.

On the live website the same detector runs inside the browser (`frontend/src/vision/`), so **Admin > Camera > Start camera** works on a laptop or phone with nothing to install.

One webcam cannot make this perfect. A video on a screen whose edges are outside the picture, or that is not recognised as a screen, can still be counted.

Camera pictures stay in memory and are never saved.

## Project structure

```
backend/
  main.py            starts the API and serves the website
  runtime.py         shared state, live updates, saving
  security.py        admin sign-in
  api/               web addresses, grouped by subject
  services/          live queues, camera, simulation, alerts, analytics
ml/
  online_predictor.py  the four methods and how they are combined
  simulator.py         simulated customers
  kalman_filter.py     smooths the camera count
  train.py             trains and compares the offline models
vision/
  detector.py  tracker_v2.py  liveness.py  roi.py
frontend/src/        React website
tests/               automated tests
```

To change the website: `cd frontend`, `npm install`, then `npm run dev`. Run `npm run build` when finished. API documentation is at http://localhost:8000/docs.
