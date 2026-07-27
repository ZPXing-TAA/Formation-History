# External Data Boundary

The transition package deliberately does not copy the large image and run
trees. Keep these as external, versioned inputs and pass them to the tools
explicitly.

| Source material | Canonical upstream location | Formation History boundary |
|---|---|---|
| Camera intake workflow and verified root manifests | `/Users/xingzhengpeng/CODEZONE/AIGC Detection/Provenance chain/camera_intake_workflow` | Provenance chain owns intake and verification; consume manifests by explicit path or versioned export |
| Real camera pilot images, label builder, and registry | `/Users/xingzhengpeng/CODEZONE/AIGC Detection/Provenance chain/real_pilot` | Provenance chain owns the pilot registry; no code, images, or registry snapshot is copied here |
| Local-editing runs | `/Users/xingzhengpeng/CODEZONE/AIGC Detection/Provenance chain/local_editing_workflow/runs` | Not copied; multi-gigabyte generated outputs |
| Pilot export generated pools | `/Users/xingzhengpeng/CODEZONE/AIGC Detection/Provenance chain/pilot_export_workflow/generated_*` | Not copied; legacy provenance-chain source |
| AI root and semantic-alignment production runs | Remote `/data4/xzp/provenance_chain_ai_root/...` | Not copied; report artifacts are preserved as snapshots |

When an experiment uses an upstream manifest, record its absolute source path,
schema version, SHA-256 digest, and export date in that experiment's run
metadata. An upstream path or label registry is not self-contained evidence:
mount the matching image root and recheck hashes before a strict split.

## Formation sample contract

New nine-class dataset writers must emit `formation_sample_v1`. The JSON
Schema, dense-label policy, semantic validator, and checked example live in
[`schemas/`](schemas/). Legacy manifests remain valid upstream evidence, but
must be adapted into this contract before entering a strict Formation History
training or evaluation manifest.
