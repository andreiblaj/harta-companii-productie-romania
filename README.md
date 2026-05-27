# Romania Industrial Geospatial Analysis

Proiect reproductibil pentru analiza capacitatii de productie din Romania: top companii din industria prelucratoare, geocodare, infrastructura rutiera majora, proximitate fata de autostrazi/drumuri expres si harta interactiva.

Surse principale:

- Termene.ro API: `https://termene.ro/api/dateFirmaSumar.php`, conform documentatiei oficiale Termene.ro pentru date generale, bilanturi, angajati si puncte de lucru.
- OpenStreetMap via OSMNX/Overpass pentru `highway=motorway` si `highway=trunk`.
- Nominatim pentru geocodare, cu cache local si rate limit.
- Referinta utila: `tudorr89/info-firme`, proiect Laravel care importa CSV-urile ONRC/data.gov.ro si expune un API peste ele.

## Output-uri

Pipeline-ul produce:

- `outputs/maps/romania_industrial_map.html`
- `data/processed/companies_clean.csv`
- `data/processed/companies.geojson`
- `data/processed/romania_roads.geojson`
- `outputs/reports/corridor_summary.csv`

## Instalare

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
cp .env.example .env
```

Completeaza `.env` cu datele abonamentului Termene.ro. Clientul suporta trei moduri:

- `TERMENE_AUTH_MODE=basic` cu `TERMENE_USERNAME` si `TERMENE_PASSWORD`
- `TERMENE_AUTH_MODE=bearer` cu `TERMENE_API_KEY`
- `TERMENE_AUTH_MODE=query_key` cu `TERMENE_API_KEY`

Pentru Termene V2, cheia UUID este folosita ca `schemaKey`, iar autentificarea testata este:

```env
TERMENE_V2_URL=https://api.termene.ro/v2
TERMENE_USERNAME=emailul_tau
TERMENE_PASSWORD=parola_ta
TERMENE_API_KEY=schemaKey-ul_tau_uuid
TERMENE_AUTH_MODE=basic
```

Documentatia Termene mentioneaza autentificare prin cont si limite lunare/zi, iar raspunsurile pot include headere `X-RateLimit-*`. De aceea proiectul include cache HTTP, backoff la `429` si checkpoint incremental JSONL.

## Rulare completa

Varianta recomandata, fara Termene, folosind data.gov.ro:

```bash
python scripts/run_data_gov_pipeline.py --top-n 100 --year 2024 --skip-osm
```

Aceasta foloseste:

- Ministerul Finantelor / data.gov.ro: `situatii_financiare_2024`, fisierul `WEB_BL_BS_SL_AN2024.txt`
- ONRC / data.gov.ro: `firme-06-05-2026`, fisierul `OD_FIRME.CSV`
- OSM/Overpass pentru drumuri majore, daca nu folosesti `--skip-osm`

Nota despre `tudorr89/info-firme`: proiectul confirma aceeasi arhitectura de baza, adica import local din `OD_FIRME.CSV`, `OD_STARE_FIRMA.CSV`, `OD_REPREZENTANTI_LEGALI.CSV`, `OD_REPREZENTANTI_IF.CSV`, `OD_SUCURSALE_ALTE_STATE_MEMBRE.CSV` si optional `OD_CAEN_AUTORIZAT.CSV`. API-ul public mentionat acolo (`lista-firme.info`) poate fi folosit doar ca enrichment oportunist; la verificare a raspuns cu Cloudflare 530, deci pipeline-ul nostru ramane bazat pe fisierele oficiale data.gov.ro.

Varianta istorica cu Termene:

```bash
python scripts/run_pipeline.py --top-n 1000
```

Rulari pe pasi:

```bash
python scripts/fetch_data_gov_top.py --top-n 100 --year 2024
python scripts/fetch_termene.py --top-n 1000
python scripts/geocode_companies.py
python scripts/extract_osm.py
python scripts/run_analytics.py
python scripts/generate_map.py
```

Daca folosesti Termene V2, endpoint-ul este pe CUI. In acest caz porneste de la un CSV cu o coloana `cui`:

```bash
python scripts/fetch_termene_by_cui.py --input data/raw/cui_seed.csv --top-n 1000
```

Pentru prima iteratie recomandata cu top 100, completeaza:

```text
data/raw/cui_seed_top100.csv
```

Pornind de la template-ul:

```text
data/raw/cui_seed_top100_template.csv
```

Rulare top 100:

```bash
python scripts/validate_termene_schema.py
python scripts/fetch_termene_by_cui.py --input data/raw/cui_seed_top100.csv --top-n 100
python scripts/geocode_companies.py --input data/processed/companies_termene_top.csv
python scripts/run_analytics.py
python scripts/generate_map.py
```

`fetch_termene_by_cui.py` pastreaza campurile existente in seed CSV daca schema Termene V2 nu le returneaza inca. Asta permite rularea hartii top 100 imediat ce exista o lista seed cu `cui`, `caen`, `turnover`, `address`, `locality`, `county`.

## Pipeline

1. Conectare la Termene.ro API.
2. Cautare companii CAEN sectiunea C, deduplicare dupa CUI.
3. Sortare top 1000 dupa cifra de afaceri disponibila.
4. Imbogatire optionala pe CUI cu date generale, bilanturi si puncte de lucru.
5. Alegerea locatiei pentru geocodare: punct de lucru/fabrica/depozit/productie daca exista, altfel sediu/adresa ANAF.
6. Geocodare incrementala si validare coordonate in bounding box Romania.
7. Extractie OSM pentru autostrazi si drumuri `trunk`/candidati drum expres.
8. Distanta pana la cel mai apropiat drum major in CRS metric Stereo 70.
9. Clustere industriale cu DBSCAN.
10. Harta HTML cu puncte proportionale cu cifra de afaceri, culoare dupa industrie CAEN, popup, clustering, heatmap si filtre.

## Date Termene.ro

Campuri extrase si normalizate:

- `name`
- `cui`
- `caen`
- `industry`
- `turnover`
- `turnover_year`
- `employees`
- `employees_year`
- `address`
- `registered_address`
- `production_location_address`
- `locality`
- `county`
- `website`
- `work_points_count`

Observatie importanta: endpoint-ul vechi Termene documenteaza cautare dupa `cod_caen`, dar disponibilitatea unei extrageri nationale complete si forma exacta a autentificarii depind de abonament. Termene V2 functioneaza pe CUI si `schemaKey`; daca schema activa returneaza doar identificarea firmei, cere de la Termene o schema care include CAEN, adresa, bilant/cifra de afaceri si angajati. Pentru V2 foloseste un fisier initial de CUI-uri si `scripts/fetch_termene_by_cui.py`.

## Infrastructura rutiera

`scripts/extract_osm.py` descarca din OSM:

- `highway=motorway`: autostrazi
- `highway=trunk`: drumuri nationale majore / candidati drum expres

Drumurile expres nu sunt intotdeauna etichetate uniform in OSM. Scriptul marcheaza `is_express_candidate=True` pentru `trunk`, ref-uri/nume care contin `DX` sau `Drum Expres`.

## Analize

`scripts/run_analytics.py` adauga:

- `distance_to_major_road_m`
- cel mai apropiat `road_class`, `name`, `ref`
- `cluster_id` pentru clustere industriale
- sumar pe coridoare in `outputs/reports/corridor_summary.csv`

Parametrii DBSCAN sunt in `src/production_ro/analytics.py`: implicit `eps_km=25`, `min_samples=5`.

## Caching si rate limits

- Cache HTTP Termene: `data/cache/termene_http_cache.sqlite`
- Checkpoint incremental Termene: `data/raw/termene_manufacturing_companies.jsonl`
- Cache geocoding: `data/cache/geocode_cache.json`
- Rate limit Termene: `TERMENE_RATE_LIMIT_SECONDS`
- Rate limit Nominatim: `NOMINATIM_RATE_LIMIT_SECONDS`

Pentru rulari repetate, pasii reiau datele salvate si evita apelurile duplicate.

## Notebook

Notebook demonstrativ: `notebooks/demo_pipeline.ipynb`.

Ruleaza-l dupa ce ai generat macar:

- `data/processed/companies_clean.csv`
- `data/processed/romania_roads.geojson`

## Limitari si recomandari

- Geocodarea sediului social poate fi diferita de locatia efectiva de productie; proiectul prefera punctele de lucru cand apar in raspuns.
- Verifica manual companiile mari cu coordonate suspecte sau fara punct de lucru.
- Pentru productie, foloseste un geocoder comercial sau intern cu SLA si licenta potrivita.
- Pentru analiza logistica avansata, adauga timpi de parcurs pe retea rutiera, noduri logistice, frontiere, porturi si terminale feroviare.
