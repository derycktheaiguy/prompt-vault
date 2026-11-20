# Prompt Vault CLI

`vault` is the command-line tool and full-screen terminal browser for [Prompt Vault](https://github.com/derycktheaiguy/prompt-vault).

```bash
pip install ./cli
vault config --url https://localhost:8443 --token pv_pat_your_token --ca-cert ./caddy-root.crt
vault search "cold email"
vault copy "Cold Email" --for claude
vault tui
```

Create a token in the web app under Settings, Personal Access Tokens. `--ca-cert` is the vault's exported local certificate authority; HTTPS certificates are always verified. See the main README's "Connect your tools" section for scopes and every command.
