# Put QueueVision online

The website runs on Render. Your camera stays on your own computer and sends only the number of people, never a picture.

```
Your computer + webcam  ---- numbers only ---->  Website  ---->  Everyone's phone or laptop
```

## 1. Upload to GitHub

Double-click **UPLOAD-TO-GITHUB.bat** in the outer folder. It stops tracking a personal photo, a database and thousands of extra files, then uploads the rest.

To do the same by hand, in the VS Code terminal, in the outer **ML queue management** folder, enter these one at a time. They do not delete anything from your computer.

```powershell
git rm -r -q --cached queue-management/frontend/node_modules
git rm -q --cached queue-management/test_frame.jpg queue-management/data/queue_management.db
git add .
git commit -m "Prepare QueueVision for deployment"
git push
```

**Keep the repository private.** Older versions in its history still contain the photo. Visitors to the website cannot see the repository.

## 2. Create the free database

1. Sign up at https://neon.com with your GitHub account. No card is needed.
2. Create a project named `queuevision`. Choose the Singapore region.
3. Choose **Connect** and copy the connection string. It starts with `postgresql://`. It contains a password, so never put it in a file or a chat.

## 3. Create the website

1. Sign up at https://render.com with your GitHub account.
2. Choose **New**, then **Blueprint**, and pick this repository. Render reads `render.yaml` and sets everything up.
3. For `DATABASE_URL`, paste the connection string from Neon.
4. For `ADMIN_PASSWORD`, choose a new password of at least 10 characters. The site refuses to start with `admin123`.
5. Wait for the build. Your address looks like `https://queuevision-xxxx.onrender.com`.

## 4. Get it ready for visitors

1. Open your address, choose **Admin** and sign in as `admin` with your new password.
2. Under **Manage queues**, replace the examples with your real queues and counters.

## 5. Connect the camera

Go to **Admin > Camera**, choose the queue and click **Start camera**. Allow the camera when the browser asks, and keep the page open. This works on a laptop or phone.

For a camera that must run with no browser open, choose **Other ways to connect a camera** and copy the command shown. Run it in the terminal on the computer that has the camera, inside `queue-management`. Keep that window open while the queue is running.

No camera? Staff can press **Add person** and **Call next** on any phone.

## Know before you rely on it

| Limit | What to do |
|---|---|
| The free website sleeps after 15 minutes without visitors, then takes about a minute to wake | A connected camera keeps it awake. For daily use, choose a paid plan |
| Neon's free plan does not expire, but allows 100 compute hours a month (about 400 hours of use at the smallest size) | Enough for a queue open during the day. Set the maximum size to 0.25 CU in Neon |
| Only one copy of the website can run at a time | Do not increase the number of instances. One is enough: 100 viewers at once were tested |
| Camera computer goes to sleep | Turn off sleep in Windows power settings. Visitors see "Camera offline" after 30 seconds |
| Photo and video protection is not perfect | Aim the camera at the line, away from TVs and posters |
| History is kept for 90 days | Set `KEEP_DAYS` in the website's settings to change it |

**Before pointing a camera at real people:** get permission from whoever runs the place, and put up a sign saying that a camera counts people and saves no pictures. Privacy rules may apply, such as India's DPDP Act, so ask the college or shop.

**Licence:** the person detector, YOLOv8 by Ultralytics, is free under the AGPL-3.0 licence. If you sell this or keep the code closed, check their commercial licence first.

## Something went wrong

| Problem | Fix |
|---|---|
| Build fails | Open **Logs** in Render and read the last lines |
| "Set ADMIN_PASSWORD to your own password" | Add `ADMIN_PASSWORD` under **Environment** |
| "The website did not accept the camera key" | Copy the command again from **Admin > Camera** |
| "Too many wrong passwords" | Wait 5 minutes |

## Another host

Any host that runs Docker works. Build the `queue-management` folder and set `ADMIN_PASSWORD`, `CAMERA_KEY` and `DATABASE_URL`.
