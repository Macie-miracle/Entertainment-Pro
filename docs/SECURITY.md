# Security

## In place

- **Passwords** are hashed with Argon2. Sign-in tokens and API keys are stored only as hashes.
- **Sign-in** is limited to 10 tries for each email and address in 15 minutes. An unknown email takes as long to refuse as a wrong password. Changing the password signs out other devices.
- **Cookies** cannot be read by scripts. Every change also needs a header that other websites cannot send.
- **Ownership** is checked on every record. Someone else's looks the same as one that does not exist.
- **API keys** cannot manage keys, passwords, providers or accounts. Each may send 120 requests a minute.
- **Provider keys** are encrypted with `VE_SECRET_KEY`, checked before saving, and never sent back.
- **Uploads** must be real audio or video. FFmpeg may open only plain media files, so a crafted playlist cannot read server files or call other addresses. Files are served so that nothing in them can run as a page.
- **Spending:** the server refuses paid jobs without an approved price, and any that would pass the monthly limit, counting jobs still waiting.
- **AI disclosure:** generated audio is labelled in the library and in the file's own information. AAC files cannot carry that label, and anyone can remove it from the others.
- **Voice cloning is not offered,** and cloned ElevenLabs voices are hidden.
- **Deleting an account** removes its data and files at once. Backups are yours to clear.

## Not covered yet

- No email verification or password reset by email, two-step sign-in, or Google and Apple sign-in.
- Uploads are not scanned for viruses.
- Audio and scripts are **not encrypted on disk** by the app. Use an encrypted disk.
- Request limits are counted in each API process and reset when it restarts. Behind a proxy, all visitors may count as one address.
- Generated audio has no hidden watermark.
- No outside security review has been done.

Text sent to Azure or ElevenLabs is handled under their terms. Choose *On this server only* for anything that must not leave.
