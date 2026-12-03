# Cookies Setup Guide

## Getting Hoyoverse Cookies

To verify codes, the application needs your Hoyoverse authentication cookies.

### Step 1: Get Cookies from Browser

1. Open your browser and go to [hoyolab.com](https://www.hoyolab.com/)
2. Login to your Hoyoverse account
3. Open Developer Tools (F12 or right-click → Inspect)
4. Go to **Application** tab (Chrome) or **Storage** tab (Firefox)
5. Navigate to **Cookies** → **https://www.hoyolab.com**
6. Copy the following cookie values:
   - `ltoken`
   - `ltuid` 
   - `cookie_token` (if available)
   - `account_id` (if available)

### Step 2: Setup cookies.json

1. Copy the example file:
```bash
cp cookies.json.example cookies.json
```

2. Edit `cookies.json` with your actual cookies:
```json
{
  "genshin": "ltoken=YOUR_LTOKEN_VALUE; ltuid=YOUR_LTUID_VALUE; cookie_token=YOUR_COOKIE_TOKEN_VALUE; account_id=YOUR_ACCOUNT_ID_VALUE"
}
```

### Example Format

If your cookies are:
- ltoken: `v2_MIHOYO12345...`
- ltuid: `123456789`
- cookie_token: `abcd1234...`
- account_id: `987654321`

Your `cookies.json` should look like:
```json
{
  "genshin": "ltoken=v2_MIHOYO12345...; ltuid=123456789; cookie_token=abcd1234...; account_id=987654321"
}
```

### Important Notes

⚠️ **Security Warning**: 
- Never share your cookies.json file
- The file is already in .gitignore to prevent accidental commits
- Cookies may expire and need to be refreshed periodically

🎮 **Game Support**:
- Currently only `genshin` cookies are required for code verification
- Other games (hkrpg, nap, etc.) use the same genshin cookies for verification

### Troubleshooting

If code verification fails:
1. Check if cookies are still valid by logging into Hoyolab
2. Refresh cookies by logging out and back in
3. Make sure cookies are properly formatted (no extra spaces/quotes)
4. Ensure the `cookies.json` file is in the project root directory
