# Walkthrough outline (about 8 minutes)

**Before recording:** open the live app once so it is awake, find a trip through a current storm, run it once so it is cached, and close tabs that show keys. Have `risk.py`, `recommend.py` and `heatmap.ts` open.

## 1. The problem and the demo (0:00–2:30)

- "The fastest route is not always the right one. What matters is the weather at each point **when the truck gets there**."
- Run the storm trip. Read the recommendation aloud: the extra time, and what is wrong with the fastest route.
- Choose the fastest route. Open its riskiest checkpoint: arrival time, wind, rain, snow, cause.
- Press play. Point out the difference: **circles show risk on arrival, shading shows the whole corridor at the slider's hour**.
- Run Los Angeles to New York at 10 miles and drag the slider.

## 2. Architecture (2:30–4:00)

- Show the diagram in `ARCHITECTURE.md`. React displays, Django decides.
- Three layers: `api` checks input, `services` runs the analysis, `domain` holds the rules.
- `domain` has no network, clock or Django code, so tests are fast and exact.
- Two steps: `plan` finds the routes and lists the forecasts needed, the **browser downloads them**, and `analyze` scores them.
- Why the browser? Open-Meteo's free limit is per IP address, and other apps on Render's shared address used it up. Each driver has their own limit.
- The browser only carries raw data. Django checks every cell, hour, unit and value, then decides everything.
- Checkpoints and heatmap share one weather download, so they cannot disagree.

## 3. Risk and ranking logic (4:00–5:45)

- `risk.py`: the highest of wind, rain and snow wins. Boundaries take the higher risk. Load only changes wind.
- Example: 38 mph is High for a light truck, but Severe above 40,000 lb.
- Matching the hour: wind is a reading at a moment, so take the higher of the two hours around arrival. Rain and snow are totals for the hour before, so take the following hour's value.
- `recommend.py`: No Travel, Severe, High, average risk, then time. Explain why No Travel was added.
- If every route is unsafe, it advises delaying. Missing weather is "unknown", never Low.

## 4. Heatmap performance (5:45–6:45)

- All 48 hours arrive in one response, so the slider makes no requests.
- First design: change one layer's colours. Measuring showed MapLibre rebuilt its tiles 2,884 times in 12 seconds.
- Final design: 49 layers, one per hour, and only opacity changes. No rebuilds, and 60 frames a second on Los Angeles to New York.
- React does not re-render the page while the slider moves.

## 5. Trade-offs and what I would do next (6:45–8:00)

- Long routes need detours through hubs, because the routing service only gives alternatives up to 100 km.
- The cache is in memory: simple and enough for one process. More would need Redis.
- Free weather limits: very long trips use larger weather cells instead of failing.
- Not covered: rest breaks, ice, fog and road closures.
- Next: suggest the best departure time, since the 48-hour forecast is already loaded.

## Questions to be ready for

- Why does the longer route win here? Which rule decided it?
- Can a user fake the weather? (Yes, but only in their own result: nothing is stored or shared. If results were shared, the server would have to download the forecasts itself, with a paid key.)
- What happens if the server restarts between the two steps? (It finds the routes again. If they changed, it rejects the forecasts and the user tries again.)
- What happens when Open-Meteo or openrouteservice is down?
- How do you know the arrival-time weather is right? (Compare one checkpoint with the raw forecast.)
- Why can two routes with slightly different risk count as a tie? (Rounding lets travel time matter.)
