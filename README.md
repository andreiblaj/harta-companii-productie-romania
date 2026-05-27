# Harta companiilor de productie din Romania

Proiect reproductibil de analiza geospatiala pentru companiile de productie din Romania, cu focus pe industria prelucratoare CAEN Sectiunea C. Pipeline-ul combina date financiare publice, date ONRC, geocodare, infrastructura rutiera OpenStreetMap si harti interactive pentru a analiza distributia industriei romanesti si conectarea ei la drumurile de mare viteza.

Aplicatia live:

https://companii-productie.atta.consulting

## Surse de date

- Ministerul Finantelor / data.gov.ro: situatii financiare anuale, fisierul `WEB_BL_BS_SL_AN2024.txt`.
- ONRC / data.gov.ro: registrul firmelor, fisierul `OD_FIRME.CSV`.
- ANAF: liste PDF cu sedii secundare pentru marii si mijlociii contribuabili, folosite optional pentru enrichment.
- OpenStreetMap via OSMNX/Overpass: `highway=motorway` si `highway=trunk`.
- Nominatim: geocodare, cu cache local si rate limit.

## Output-uri

Pipeline-ul produce:

- `public/index.html`: harta statica publicata pe Cloudflare Pages.
- `outputs/maps/romania_industrial_map.html`: harta principala.
- `outputs/maps/romania_industrial_cluster_map.html`: vizualizarea cu clustere.
- `data/processed/companies_clean.csv`: companii geocodate si curatate.
- `data/processed/companies.geojson`: companii cu coordonate si indicatori spatiali.
- `data/processed/romania_roads.geojson`: reteaua rutiera majora.
- `outputs/reports/corridor_summary.csv`: sumar logistic pe coridoare.

## Instalare

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
cp .env.example .env
```

Variabilele utile din `.env`:

```env
NOMINATIM_USER_AGENT=production-ro-geospatial-analysis
NOMINATIM_RATE_LIMIT_SECONDS=1.1
CLOUDFLARE_API_TOKEN=
```

## Rulare rapida

```bash
python scripts/run_data_gov_pipeline.py --top-n 100 --year 2024 --skip-osm
```

Pentru top 1000:

```bash
python scripts/run_data_gov_pipeline.py --top-n 1000 --year 2024
```

Scriptul complet ruleaza:

1. descarcare date financiare de pe data.gov.ro;
2. filtrare CAEN Sectiunea C;
3. selectie top companii dupa cifra de afaceri;
4. enrichment ONRC cu nume, adresa, localitate, judet si website;
5. geocodare incrementala;
6. extractie OSM pentru autostrazi si drumuri majore;
7. analiza distantei fata de cel mai apropiat drum major;
8. clusterizare industriala;
9. generare harti HTML.

## Rulare pe pasi

```bash
python scripts/fetch_data_gov_top.py --top-n 1000 --year 2024
python scripts/geocode_companies.py --input data/processed/companies_top.csv
python scripts/extract_osm.py
python scripts/run_analytics.py
python scripts/generate_map.py
python scripts/generate_cluster_map.py
```

## Harta interactiva

Harta principala include:

- companii reprezentate prin cercuri;
- dimensiuni pe 5 niveluri dupa cifra de afaceri;
- culori dupa industria CAEN;
- judete colorate dupa cifra de afaceri cumulata;
- autostrazi si drumuri majore suprapuse peste harta;
- filtre dupa judet, industrie CAEN si cifra de afaceri minima;
- popup cu nume companie, CAEN, cifra de afaceri, angajati, adresa si calitate geocodare;
- pie chart cu distributia cifrei de afaceri pe industrii CAEN.

Vizualizarea de clustere foloseste Supercluster in browser: la zoom mic agregheaza companiile, iar la zoom mare le separa.

## Analize

`scripts/run_analytics.py` adauga:

- `distance_to_major_road_m`;
- cel mai apropiat `road_class`, `name`, `ref`;
- `cluster_id` pentru clustere industriale;
- sumar pe coridoare in `outputs/reports/corridor_summary.csv`.

Parametrii DBSCAN sunt in `src/production_ro/analytics.py`: implicit `eps_km=25`, `min_samples=5`.

## Caching si date locale

Datele brute si cache-urile locale nu sunt versionate in Git:

- `data/raw/*`
- `data/cache/*`
- `data/interim/*`
- `data/processed/*.csv`
- `data/processed/*.geojson`
- `cache/*`

Pentru rulari repetate, pipeline-ul refoloseste fisierele descarcate si cache-ul de geocodare atunci cand exista local.

## Deploy Cloudflare Pages

Build-ul static folosit de Cloudflare este in `public/`.

```bash
./scripts/deploy_cloudflare_pages.sh
```

Proiectul este configurat prin `wrangler.toml`.

## Notebook

Notebook demonstrativ:

- `notebooks/demo_pipeline.ipynb`

Ruleaza-l dupa ce ai generat macar:

- `data/processed/companies_clean.csv`
- `data/processed/romania_roads.geojson`

## Limitari

- Datele ONRC indica de multe ori sediul social, nu fabrica efectiva.
- Pentru o analiza finala de investitii/logistica, companiile mari trebuie verificate manual cu surse suplimentare.
- Geocodarea gratuita Nominatim este utila pentru prototipare, dar pentru productie este recomandat un geocoder cu SLA si licenta potrivita.
- Drumurile expres nu sunt etichetate uniform in OSM; proiectul trateaza `trunk` ca drum major / candidat expres.
