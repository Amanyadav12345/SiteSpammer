# SiteSpammer

`find_site.py` searches Google in Chrome, Edge and/or Firefox, scans result pages until a target domain appears, then clicks it.

## Setup

```
pip install -r requirements.txt
```

## Usage

Edit `keywords.txt` (one phrase per line), then:

```
python find_site.py                       # every keyword, Chrome, spectradcim.com
python find_site.py --browser firefox
python find_site.py --browser all --pages 15
python find_site.py --query "what is DCIM"
python find_site.py --domain example.com --keywords other.txt
```

If Google shows a captcha, solve it in the browser and press Enter in the terminal.
