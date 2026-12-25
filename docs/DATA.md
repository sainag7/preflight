# Data

| Source | Status | Location | Terms |
|---|---|---|---|
| STELLA, revision `e6d07c0a` | Downloaded | `data/raw/stella/` (gitignored) | CC-BY-4.0, credit the authors |
| NTRS | Phase 4 | - | Harvesting allowed; index full text only under the rule in `RECON.md` |
| LLIS | **Blocked on Sai** | - | No explicit reuse terms found |
| NASA standards | Phase 4 | - | Check each PDF's distribution statement |

To fetch STELLA again:
```bash
uvx --from huggingface_hub hf download telepix/STELLA corpus.jsonl queries_en.jsonl qrels/test.tsv --repo-type dataset --revision e6d07c0aa574d503651810fc107e0df65f26d516 --local-dir data/raw/stella
```
`corpus.jsonl` SHA-256: `726d974e7ab387550d09f21bbbf59cfbc2f15da5284e16233f9be56e5a7b33dc`
