# Multi-Provider Configuration Notes

`previs-mvp` selects infrastructure, messaging, persistence, flow execution, and model implementations from configuration (`Settings` / `.env`) rather than hardcoding vendor SDKs inside pipeline stages.

## Switching Profiles

1. Render a baseline profile block from `infra/cloud_profiles.example.json`:
   ```bash
   python3 scripts/render_cloud_env.py --profile aws