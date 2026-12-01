# Contact Wrangler: Product Spec (v0.1)

An iPhone app that brings iCloud and Gmail contacts together in one place, keeps them matching, and makes tagging, cleanup and remembering people easy.

Clickable prototype: `design/prototype.html` (open it in any browser).

## Problems it solves

1. **Gmail and iCloud get out of sync.** iOS keeps a separate address book for each account and shows them merged. An edit is saved to only one of them, so the copies drift apart.
2. **Duplicates and messy data:** the same person saved twice, contacts with no name, phone numbers in mixed formats.
3. **No real grouping or tags.** iOS groups are hidden, and Gmail labels don't sync to iOS reliably.
4. **No memory of context:** how you met someone, when you last talked, what you meant to follow up on.
5. **Bulk actions are painful.** There's no easy way to tag, move, merge or delete many contacts at once.

## Approach: on-device, no server

The user adds their Gmail account in iPhone Settings with Contacts turned on. iOS then exposes the iCloud and Gmail address books to apps as separate **containers**, through Apple's Contacts framework (`CNContactStore`). The app reads both, compares them, and writes fixes back to both. Google syncs its copy over CardDAV as it normally does.

- No account, login or backend, and contact data never leaves the phone.
- App-only data (tags, how-we-met notes, follow-ups, last-talked dates) is stored with SwiftData and backed up through the user's own iCloud (CloudKit private database).
- Possible later version: a direct Google People API connection, for features CardDAV doesn't carry (such as Gmail labels). That adds OAuth and Google's app verification process, so it's out of scope for v1.

## Screens (v1)

### 1. Contacts
- One list of all contacts from every account, sorted by last name.
- Each row shows small badges for the accounts it lives in (iCloud, Gmail), plus a dot when it's out of sync.
- Search covers name, company, email and phone.
- Tag chips filter the list.
- A cleanup banner shows the count of sync conflicts, duplicates and fix-ups.
- **Select mode** offers bulk actions: Tag, Copy to account, Merge, Delete (with a confirmation step).

### 2. Contact card
- Standard info: phones, emails, company.
- **How you know them:** how we met, last talked, the next follow-up.
- **Saved in:** which accounts hold this person and whether the copies match, with a one-tap "Copy to Gmail/iCloud" and "Fix in Sync Doctor".
- Tags, with a button to add one.

### 3. Cleanup
- **Out of sync (Sync Doctor):** matches people across the iCloud and Gmail containers (same phone or email, or a similar name). Shows each differing field side by side. "Use iCloud" or "Use Gmail" writes that value to both copies.
- **Duplicates:** pairs within or across accounts, with "Merge into one" or "Not the same" (remembered so it isn't suggested again).
- **Fix-ups:** normalise phone formats, name contacts that have no name, and flag empty contacts.

### 4. Follow-ups
- Reminders tied to a person ("Call Grandma for her birthday"), shown in order with overdue ones in red.
- Optional local notifications.

### 5. Tags and smart lists
- User tags with counts.
- Smart lists that update automatically: Out of sync, Only in iCloud, Only in Gmail, No contact in 6+ months.

## Technical notes

| Topic | Plan |
|---|---|
| UI | SwiftUI, iOS 17+ |
| Contacts access | `CNContactStore`, `CNContainer` per account, `CNSaveRequest` for writes; ask for full access (iOS 18 limited access is also handled) |
| App data | SwiftData + CloudKit private database |
| Matching | Normalise phones to E.164 and lowercase emails, then fuzzy-match names (e.g. Mike ≈ Michael) |
| Safety | Before any bulk write, take a local snapshot (vCard export) so changes can be undone |
| Notes field | Reading or writing the iOS contact *Notes* field needs a special Apple entitlement, so "how we met" etc. are stored in the app's own data instead |
| Last talked | iOS doesn't give apps call or message history, so the user sets it manually or with a quick "Talked today" button |

## Fix available today (no app needed)

Settings → Apps → Contacts → **Default Account**: choose one account. New contacts then go to one place only. The app's bulk "Copy to" action can consolidate the older ones later.

## Building without a Mac

- **Swift Playgrounds on an iPad** can build and run SwiftUI apps, and can publish to TestFlight or the App Store.
- **A rented cloud Mac** (MacinCloud, AWS EC2 Mac, etc.) runs Xcode remotely.
- Installing on a phone long-term, or publishing, needs an Apple Developer account ($99/year).

## Milestones

1. Prototype review: agree on the screens and features. **← we are here**
2. Read-only MVP: unified list, account badges, Sync Doctor detection, duplicate detection.
3. Write support: resolve conflicts, merge, bulk tag, copy and delete, with undo snapshots.
4. Context features: how we met, follow-ups with notifications, smart lists.
5. TestFlight beta on your own phone.
