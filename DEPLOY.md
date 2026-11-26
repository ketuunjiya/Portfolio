# Put the portfolio online (Render)

Your site needs a host that can run Python. These steps use Render. Any Docker host works the same way.

1. Push this folder to your GitHub repo (`ketuunjiya/Portfolio`) so `Dockerfile` and `render.yaml` sit at the top level.
   The `database/` folder is ignored on purpose: it holds your admin password hash and enquiries.
2. On render.com: New > Blueprint > pick the repo. Render reads `render.yaml`.
3. When asked, set **ADMIN_PASSWORD** (your admin login, 8+ characters). Set **SITE_URL** to your real address once you have it.
4. Deploy. Open `https://<your-service>.onrender.com/` for the site and `/admin.html` for the admin.
5. Optional: add your own domain in Render > Settings > Custom Domains, then update SITE_URL and submit `/sitemap.xml` to Google Search Console.

Your 6 current projects load automatically the first time (from `portfolio-data.json`).
Photos you add later and all enquiries are stored on the persistent disk (`/data`), so redeploys keep them.
Back them up from Render's disk snapshots.
