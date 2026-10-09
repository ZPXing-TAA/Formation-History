# CS4487 Seedream PC resume package

This package resumes the existing CS4487 Seedream 5.0 Pro tasks on a Windows PC. It contains only task instructions and a client for the official Volcengine Ark API. It does not contain the API key, source photographs, generated images, or private credentials.

The model and collection task are fixed: `doubao-seedream-5-0-pro-260628`, with the frozen prompt and source photo for each task. `tasks/pending_tasks.jsonl` contains 112 tasks from the five already-prepared Seedream-A batches that had no output in the ss420h run when this package was exported. Tasks that already had an output were left out to avoid paying for them again. This is the currently prepared queue, not the full 1,500-image quota; future batches still need fresh-source planning and contract gating before their prompts can be added.

## Requirements

- Python 3.10 or newer
- Pillow: `py -m pip install Pillow`
- The original CommonCatalog-CC-BY-100K source photos available on this PC
- A valid Ark API key with access to Seedream 5.0 Pro and sufficient account balance

## Run on Windows PowerShell

Open PowerShell in this package directory. Set the source root to the directory that contains `images/`, then run:

```powershell
py -m pip install Pillow
py .\scripts\run_tasks.py `
  --manifest .\tasks\pending_tasks.jsonl `
  --source-root "D:\datasets\commoncatalog-cc-by-100k" `
  --output-root "D:\cs4487-seedream-output"
```

The runner prompts for `ARK_API_KEY` without echoing it. The key stays in process memory and is not written to disk, arguments, logs, or the output metadata. The script uses the documented Ark HTTPS endpoint directly; it does not use Ofox or an OpenAI-compatible relay. If this PC needs a proxy, configure `HTTPS_PROXY` in the current PowerShell session before running. Do not put the key in the command line or commit a `.env` file.

The runner processes tasks sequentially. It skips a task whenever its output image already exists, appends one result per attempted task to `editor_ledger.jsonl`, and does not retry failed API requests automatically. Rerun the same command to continue after a network or account issue; completed images are skipped. Review failures in the ledger before retrying.

## Outputs and return to the collection

Output images are written under `outputs/<task_id>.png`; native Ark images are kept beside them as `<task_id>.native.png`. API metadata is in `metadata/<task_id>.json`, and attempt results are appended to `editor_ledger.jsonl`.

These are raw editor outputs only. They do not count as formal accepted dense-mask samples. To finish the original collection pipeline, copy each successfully generated image and metadata to the `remote_output_path` and `remote_metadata_path` recorded in the manifest (or use those fields to map them back into the matching batch), then run the collection's existing verifier, post-edit mask, reconstruction, and final VLM acceptance stages. Preserve the frozen task IDs, prompts, seeds, and class order `[photographic, ai-generated]`.

The source photograph must resolve as `<source-root>/images/<source_image_filename>`. The source images themselves are not included in this Git package.
