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
- Each request starts an authenticated loopback-only server; terminate the
  process after the request. No provider credentials in the child's environment.
- No tool calls, no execution of generated text, no model access to Discord,
  guild records or conversation history. Neural text is labelled experimental.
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
