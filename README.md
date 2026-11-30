# Understory

Understory is an iPhone app and a website ([understoryapp.org](https://understoryapp.org)) for volunteers who protect conservation land from invasive plants. It helps us determine where patches of invasives are located and how they will spread, so Understory can allocate our volunteer hours effectively. Any web search can name a plant, but Understory tells a volunteer whether to pull it and how. The phone answers with **PULL**, **DON’T PULL**, **INSPECT**, or **OTHER INVASIVE**, and a conformal test limits saying PULL for a native to 1%. Out of 16,987 Massachusetts photos that were not part of training, it caught 92.5% of invasives and only said PULL for 0.8% of natives.

Understory’s simulator, developed from 42 published studies and lidar habitat maps, predicts how invasive patches will spread over five years. Based on the workday timeslot and the volunteers licensed to apply herbicide, the optimizer splits the crew into groups of 2 to 5 and routes them to the patches that prevent the most spread. In simulations of Turning Mill Pond, three volunteers in two hours prevented 48% more future spread with Understory’s plan than with the standard trail order, and the lead steward can follow each group on a live map. The app also identifies spotted lanternfly and its egg masses, and its town forecast, made with data only through 2025, expected 57 new towns in 2026 while 55 were actually listed. Understory is tested by the people it serves on Wright Farm and Turning Mill Pond and by three fellow Lexington stewards.

## Inspiration

I’m the Lead Steward for Wright Farm and Turning Mill Pond, two of Lexington’s 26 official conservation areas. Clearing bittersweet with more than 20 volunteers at Hayden Woods in September, I realized that one of the hardest parts of large workdays was figuring out if a plant was an invasive species. Meanwhile, spotted lanternfly had reached 22 of the 23 towns in the Fifth Congressional District. Epidemiologists determine who is infected and where a pathogen will spread, while stewards answer these exact questions for each invasive species. I created Understory to give every steward and volunteer in our district a trustworthy resource that is simple enough for anyone to use on their first workday.

## How it works

Every Massachusetts photo, along with every photographer who posted one, is used only for testing. A BioCLIP 2 model adapted with LoRA is distilled into a classifier built on BioCLIP’s pretrained image tower, which is only 58 MB with an accuracy of 90.7%. Identifying and forecasting both run offline on the phone, and on iPhones without lidar, Depth Anything V2 scaled with ARKit’s motion tracking estimates each patch’s area. The integrodifference spread model in C++ runs in the browser through WebAssembly and natively on iPhones through Swift, and a Timefold planner solves the team orienteering problem with time windows. Species distribution models were trained by overlaying 22,271 iNaturalist sightings onto lidar vegetation scans and terrain maps, and the lanternfly’s Bayesian hazard model combines municipal iNaturalist effort data with transportation vectors and neighboring infestation pressures.

## In the future

Under the state’s Wetlands Protection Act, activity within 100 feet of a wetland requires the Conservation Commission’s approval. Understory could map these buffers from the state’s wetland maps, which it already uses to predict invasive habitat, and remind the crew to check with the Conservation Division before removing or treating invasives near one.

## Repository

| Folder | What it holds |
|---|---|
| `apps/web` | The website |
| `apps/ios` | The iPhone app |
| `services/api` | The API for field sync, forecasts, workday plans, and the live view |
| `services/planner` | The Timefold workday planner |
| `core/sim` | The C++ spread simulator and its Python, WebAssembly, and Swift versions |
| `research` | The code behind each figure on the website |
| `data` | The data the API and website read |
| `deploy` | Deployment scripts |
