# Put the portfolio online for free (Render free plan)

Your site needs a host that can run Python. These steps use Render's free plan.

1. On render.com sign in with GitHub, then New > Blueprint, and pick the `Portfolio` repo. Render reads `render.yaml`.
2. When asked, set **ADMIN_PASSWORD** (your admin login, 8+ characters). Leave SITE_URL empty for now.
3. Deploy (a few minutes). Open `https://<your-service>.onrender.com/` for the site and `/admin.html` for the admin.
4. Copy that address into the SITE_URL setting (Render > Environment) so Google sitemaps use the right address.

## What the free plan means (important)
- The site "sleeps" after about 15 minutes with no visitors. The next visitor waits roughly 30-60 seconds while it wakes.
- Free plans have no persistent disk. Each restart or redeploy resets the online database to your 6 saved projects
  (loaded from `portfolio-data.json`). So projects, photos and contact-form enquiries added **on the live site** are temporary.
- To keep new work permanently: add it by running the site on your computer (VS Code, press F5), then update
  `portfolio-data.json` and the images in the repo and push to GitHub.

## Want admin edits and enquiries to stay forever?
Switch to a paid plan with a disk: in `render.yaml` set `plan: starter` and add
```
    disk:
      name: portfolio-data
      mountPath: /data
      sizeGB: 2
```
