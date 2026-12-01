# Contact Wrangler for Windows

Merges your iCloud and Google contacts into **one clean contacts file**, using fixed rules. It runs on your own laptop: nothing is uploaded, and your original files are never changed.

## Step 1: Export everything

### iCloud (on your Windows laptop)
1. **On your iPhone first:** Settings → *your name* → iCloud → Contacts (under "Saved to iCloud", tap *See All* if needed) must be **on**. Contacts saved only "On My iPhone" aren't in iCloud and won't be exported.
2. On the laptop, go to **icloud.com/contacts** and sign in.
3. Click any contact, then press **Ctrl+A** to select all of them.
4. Click the **⋯** (or gear) button and choose **Export vCard**.
5. You get one `.vcf` file. It includes everything, photos too, built into the file.

### Google
1. Go to **contacts.google.com**.
2. Click **Export** (in the toolbar, or under *Fix & manage*).
3. Choose **Contacts** (all of them) and the format **vCard (for iOS Contacts)**, then **Export**.
4. Google sometimes puts profile photos in the file only as web links. Contact Wrangler downloads those and builds them into the clean file.
5. *Optional extra backup:* **takeout.google.com** → *Deselect all* → tick **Contacts** → *Next step* → *Create export*. You can add the unzipped folder to the app as well; duplicates between the two are merged automatically.

Keep both downloaded files. **They are your backup.**

## Step 2: Run the app

**Easiest way:** download `ContactWrangler.exe` (see "Getting the app" below) and double-click it.

1. **Add files…**: choose both `.vcf` files.
2. Check the options (the defaults are sensible) and your country.
3. Click **Clean up my contacts**.
4. The report opens in your browser. Review it.

Windows may warn "Windows protected your PC" because the app isn't from a known publisher. Click **More info → Run anyway**.

## What you get

| File | What it is |
|---|---|
| `contacts-clean.vcf` | Your merged, cleaned contacts: the file to import |
| `contacts-clean-google-part1-of-N.vcf` | Only if the file is too big for one Google import (over 2,500 contacts or 18 MB) |
| `set-aside-empty.vcf` | Contacts with no phone, email or address, kept separately in case you want any back |
| `report.html` | Every merge, fix and problem, with a search box |

## The rules

**Treated as the same person (merged):**
1. Same email address
2. Same phone number, and names that fit together (e.g. "Dana" and "Dana Whitfield", "Mike Chen" and "Michael Chen")
3. Exactly the same full name (two words or more)

**Listed as "possible duplicates" but NOT merged:**
- Same phone number with clearly different names (e.g. a shared home line)
- Similar names (nickname and same last name) with nothing else in common
- The same one-word name ("Mom") with different details

**When merging:**
- Every phone number, email, address, website and date from every copy is kept, without duplicates
- Name: the fullest version (e.g. "Michael Chen" over "Mike Chen")
- Job title, company, birthday: from the most recently edited copy
- Notes: all distinct notes are kept
- Photo: the biggest one
- iCloud groups and Google labels become labels on the contact

**Automatic fixes:**
- Phone numbers formatted the same way (e.g. `+1 415-555-1234`)
- Names in ALL CAPS or all lower case fixed ("PRIYA SHAH" → "Priya Shah")
- Contacts with no name but a company are named after the company
- Photos shrunk to under 200 KB (iCloud rejects bigger ones)

**Flagged for you (kept, listed under "Needs a look"):** phone numbers that look wrong, invalid emails, no name, no way to contact.

## Step 3: Import

Choose **one home** for your contacts. Keeping copies in both iCloud and Google is what makes them drift apart.

- **Google (recommended if you use Gmail):** contacts.google.com → select all → delete (deleted contacts stay in Trash for 30 days; *Fix & manage → Undo changes* can also roll back). Then **Import** → choose `contacts-clean.vcf` (or each *part* file).
- **iCloud:** icloud.com/contacts → select all (Ctrl+A) → delete. Then **+** → **Import Contact** → choose `contacts-clean.vcf`.

Then, on your iPhone: if Google is the home, go to Settings → Apps → Contacts → Default Account and choose Gmail, and turn off iCloud Contacts. Otherwise the phone may show every contact twice.

## Getting the app

Every change to this folder is built into `ContactWrangler.exe` automatically by GitHub:
GitHub → this repository → **Actions** tab → **Build Windows app** → the latest successful run → **Artifacts** → `ContactWrangler-Windows` (you need to be signed in to GitHub). Unzip it to get the `.exe`.

### Or run it with Python
Install Python 3.12 from python.org (tick "Add to PATH"), then in this folder:
```
pip install -r requirements.txt
python ContactWrangler.py
```
Command-line use: `python ContactWrangler.py icloud.vcf google.vcf --out results` (see `--help`).
