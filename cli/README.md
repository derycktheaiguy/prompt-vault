# Prompt Vault CLI

`vault` is the command-line tool and full-screen terminal browser for [Prompt Vault](https://github.com/derycktheaiguy/prompt-vault).

```bash
pip install ./cli
vault config --url https://localhost:8443 --token pv_pat_your_token
vault search "cold email"
vault copy "Cold Email" --for claude
vault tui
```

See the main README's "Connect your tools" section for creating a token, token scopes, and every command.
