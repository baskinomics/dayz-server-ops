# PermissionsFramework (Community Online Tools)

After the first server boot with `@community-online-tools`, run:

```bash
python3 -m dayzctl capture-defaults
```

This pulls the generated `PermissionsFramework/` structure into Git. Add your Steam64 ID(s) to the admin role configuration (matching `COT_ADMIN_STEAM64_IDS` in `~/.local/share/dayz-server/secrets.env`), verify JSON syntax with `python3 -m dayzctl validate`, and deploy with `python3 -m dayzctl sync`.

> Note: Keep private passwords out of this directory; Steam64 IDs are public identifiers, but avoid committing anything sensitive if you keep the repo public.
