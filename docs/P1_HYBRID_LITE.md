# P1 Hybrid Lite — deployment and acceptance checklist

This optional runtime targets the existing 2048 MiB Discloud allocation. It does
not install a model at bot startup and does not add an ML dependency to the
default Python requirements. Rules and verified local knowledge always run first.

## Provisioning (deployment owner)

### One-time installer for compatible Linux x86_64 hosting

From the deployed project directory, run:

    python prime_p1_install.py

The installer pins the model revision, checks the publisher SHA256, downloads
the fixed llama.cpp b13170 CPU archive only if GitHub's release API supplies a
SHA256 digest, and stages the files before publishing the installation. It
requires at least 1600 MiB free disk and a security-updated Python tarfile
implementation. It never runs the model, changes the RAM plan, or edits the
live bot's environment. This release and archive layout still require testing
on the actual host. If the release API or download is unavailable, installation
fails without replacing existing files.

The default installation under ~/.local/share/prime-p1/b13170 is detected
automatically by normal main.py startup, using the pinned model checksum and
fixed runtime layout. No shell file is executed or new download started.
Explicit P1 environment variables take precedence, including P1_NEURAL_ENABLE=0.
For custom directories, configure all four variables in the host's supported
environment settings. The bot still requires the separate per-guild neural
toggle, and validates the checksum and memory before inference. Confirm the
installed directory survives host updates and container recreation.
If hosting does not allow terminal access, perform the
installation on a compatible Linux build machine and provision the verified
files through the host's supported upload method. Confirm disk quota first.

### Manual provisioning alternative

1. On a compatible Linux machine, obtain a trusted recent CPU build of llama.cpp
   supporting Qwen3.5 (including its shared libraries). Use its official releases:
   https://github.com/ggml-org/llama.cpp/releases
2. Obtain a **text-only** Qwen3.5-0.8B Q4_K_M GGUF from a trusted distributor.
   Example catalog: https://huggingface.co/bartowski/Qwen_Qwen3.5-0.8B-GGUF
   Check license, pinned revision and publisher checksum. No vision projector
   is required. The model must fit the 700 MiB file cap.
3. Provision the files on the host in a private persistent directory. Verify
   binary compatibility and shared libraries. The Discloud runtime must allow
   child processes, loopback HTTP, and access to the container memory cgroup.
   Do not add model weights, binaries, tokens, or private files to Git.
4. Configure the bot's deployment environment (absolute paths, verified digest):

       P1_NEURAL_ENABLE=1
       P1_LLAMA_SERVER=/private/p1/bin/llama-server
       P1_GGUF_PATH=/private/p1/models/Qwen3.5-0.8B-Q4_K_M.gguf
       P1_GGUF_SHA256=<publisher-verified-64-hex-sha256>

   The executable and model must be supplied by the operator, not by guild
   managers. Use sha256sum to compare the local file with the pinned publisher
   checksum. Never blindly trust a checksum calculated from an untrusted file.

5. Restart normally. Open AI > P1 المحلي > المحرك الهجين. Use the readiness
   button before enabling the per-guild neural option. The separate expanded
   knowledge toggle works without weights. If the host does not expose a finite
   cgroup memory limit, the model will not run.

## Hard application limits

- 1152 MiB remaining cgroup memory required before starting the child.
- Terminate if remaining memory drops below 320 MiB; poll every 200 ms.
- 1024-token context, 160 new tokens, one CPU thread, one request at a time.
- 40-second overall inference timeout (including cold start), 60-second
  cooldown after failure. No queued inference.
- Each request uses an authenticated loopback-only server. By default the
  process exits after inference. The optional warm toggle retains it for at
  most 12 idle seconds, with 512 MiB headroom required for reuse and the
  existing 320 MiB emergency stop. No provider credentials in the child environment.
- Model proposals are JSON validated against the reviewed capability registry;
  numeric evidence, explicit targets, native policy checks and human confirmation
  govern execution. No model access to Discord or guild records. Optional chat
  context is separate from action interpretation. Neural text is experimental.
- Memory checks are preventive, not a guarantee against a sudden OOM. The bot
  also runs image rendering and games; measure under representative load.

## Acceptance

Test first in an isolated guild, with the neural option off:

- Test P1 / p1 / PRIME / برايم, native commands and confirmations.
- Test the expanded knowledge toggle with accessible and inaccessible sources.
- Check the resource endpoint: "eligible" is a preliminary resource check, not
  proof that the model can load. It does not run inference.
- If eligible, enable neural inference in the test guild only. Send a short
  general question that has no native answer; verify the labelled private reply.
- While playing a game/rendering cards, record latency, memory, process exit,
  bot heartbeat and failure behavior. Verify requests are not queued.
- Try a tool-call-shaped instruction; no Discord action may be dispatched.
- Disable if it runs slowly, memory pressure rises, or cgroup checks fail.

If no compatible runtime or enough memory is available on Discloud, keep
local_neural disabled. The rules and expanded local knowledge remain usable.
Use a separate compute host for a larger model rather than weakening guards.

This is an integration and test plan, not evidence of a successful inference
on the production hosting environment. Deployment and real model testing
must be performed before enabling it for members.

## V2 options and limitations

- Conversation context: opt-in, up to two recent safe-text turns in memory,
  per guild/channel/user, logical expiry after 3 minutes; only the latest pair
  is sent to chat generation. Clear with P1 انس المحادثة. No action is inferred
  from retained chat. Context is not persisted across restarts.
- Public chat: opt-in for model-only general replies; verified knowledge and
  contextual replies remain private. No mention notifications.
- Feedback: opt-in, explicitly submit P1 تصحيح: عبارة. Share only general,
  non-sensitive examples. The temporary review queue is capped at 20 per guild
  and expires after one day or a restart. Review in the hybrid status panel;
  approve read-only corrections as phrase=read_identifier, then save settings.
  No automatic fine-tuning or approval of administrative actions.
- Capability registry: supported actions, safe service-menu entries, and
  current read adapters; newly added supported capabilities belong here. This
  is not permission to call arbitrary new Slash callbacks.
- Dynamic channel lists: current member visibility checks, maximum 15 text or
  voice channels. Other existing read adapters and approved sources retain ACLs.
- Compound requests: two explicitly separated channel steps, only existing
  allowed sequences; policy rechecked per step. No automatic rollback.
- Monitoring: transient per-guild counts and mean interpretation latency.
  Recognition percentage measures accepted proposals, NOT semantic accuracy.
- Local model persona follows the configured name and tone. All optional
  additions start disabled except existing settings; enable individually.

Test cold/warm latency, memory pressure, Arabic quality, context isolation,
private knowledge, numeric mismatches, and actual Discord confirmations in
an isolated guild before enabling broadly. Mock tests do not prove the 0.8B
model understands every dialect or that production resource limits are safe.

## P1 Intelligence Studio

- Smart Thinking prefers exact native actions, approved reads and existing service adapters; the local model handles remaining natural-language requests. The interpreter uses a compact JSON prompt and a catalog limited to registered, reviewed native callbacks.
- Auto Discovery derives menus from existing P1 service adapters and checks live command registration. Specific game names must occur in the user's text and resolve uniquely to an enabled configured game. New unrestricted Slash callbacks are never automatically executable.
- Self Diagnostics reports host activation, installed files, memory headroom, cooldown, and missing registered capabilities. The Studio suggests checks; it does not repair Discord permissions or host files automatically.
- Knowledge Graph: `P1 خريطة صلاحياتي` privately reports the requester's own roles and up to 15 visible text channels with effective read/write permissions, rechecking each channel. It is a bounded access graph, not a complete database graph of all server services.
- Personalization: when the existing personal preferences option is enabled, `P1 تذكر اني افضل اسلوب رسمي` (or `ودي`, `مرح`) stores the chosen tone for 30 days. `P1 انس تفضيلاتي` removes tone and display preferences. No inferred personality or private chat history is persisted.
- Training Lab: six synthetic dialect/ambiguity cases run actual local inference on demand. Expected intents and arguments are checked without executing Discord commands. Passing the mock CI tests does not establish model accuracy.
- Live Monitor: authenticated shared-runtime counters, current headroom, waiting requests, recent latency, cooldown and guild-scoped interpretation/Guardian information. The monitor refreshes while its page is visible.
- Guardian (optional): blocks a small conservative set of instruction-override/mass-target phrases; alerts the guild owner after repeated requests within ten minutes. No automatic punishment. This is heuristic detection, not comprehensive prompt-injection protection.
- Smart Fallback (optional): if local inference is unavailable, only the existing fixed public-question allowlist may reach an explicitly enabled external provider. No raw prompt, user identity, guild records, or moderation request is forwarded.
- Recovery: one active inference; optional maximum two waiting requests, each with an eight-second wait. Inference retains the existing 40-second timeout, resource checks and failure cooldown. Failed or idle children are cleaned up; later requests may restart the runtime after the cooldown. No bot restart or automatic asset reinstall.

The dashboard includes independent Monitor, Lab and Feedback Review destinations. Feedback approval edits the existing revisioned configuration draft and requires saving; rejection removes the temporary sample. The new queue, Guardian and smart fallback toggles default off. Enable and validate one at a time on the existing 2 GiB Discloud plan. Production model accuracy, actual memory usage and Discord interactions require live validation after CI.
