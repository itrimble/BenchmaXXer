## BOSGAME setup

`guide/index.html` is the hand-written hardware guide: BIOS graphics reservation, the 120 GiB ceiling, ROCm, a TensorFold build, then verify and undo. `CLAUDE.md` in that repository says the HTML guide still states that its instructions had not been tested on a physical M5, and that its BIOS diagram is illustrative rather than a screenshot. The changelog after that records real runs on strix1 and strix2. Read the guide's own disclaimer next to the changelog. Do not treat the diagram as a photograph.

`guide/setup-fleet.sh` is the script entry. On a Mac it can be syntax-checked. It refuses to change a machine unless it is running on Linux as the non-root desktop user.

```bash
bash -n guide/setup-fleet.sh
bash guide/setup-fleet.sh --help
bash guide/setup-fleet.sh status
```

`status` is the mode that works on any OS. `up` is the turnkey path. It asks once, uses sudo, and may ask for the disk passphrase if TPM unlock is not enrolled. It then offers a reboot. Run `up` again after the reboot to validate.

![Figure. The `up` branch in the order the script calls its stages. Drawn 26 November 2026 from `guide/setup-fleet.sh`. Opt-in modes such as `engines` are not in this list. The drawing source is `assets/diagram-setup-up.svg`.](assets/diagram-setup-up.png)

### Modes an operator actually types

| Command | What it does |
| --- | --- |
| `up [--hostname NAME]` | Turnkey setup. `--hostname` renames the machine first, including Tailscale when Tailscale is up. |
| `status` | Last recorded result of each stage. |
| `recheck` | Rerun the read-only checks. |
| `m5-check` | Hardware, active GPU memory, ROCm tools. |
| `m5-memory-apply` | Write the 120 GiB ceiling. Asks for the word `APPLY`. Does not reboot. |
| `m5-rocm-install` | Interactive Arch update and the distro HIP SDK. |
| `rocm-user` | Per-user ROCm 10.2 for gfx1151 under `~/.local/opt`. No sudo. `/opt/rocm` stays the pacman copy. |
| `engines` or `engines check` | Opt-in. Builds or reports Strata, TensorFold, and StrixFold. Not part of `up`. |
| `headless` | Mask sleep targets and enable linger, so user units survive logout. |
| `remote-desktop` | wayshare and gliff. Asks for a password once. Do not put that password in a command line or a file. |
| `models-bench` | The site's benchmark plan. Writes a receipt under `~/models/runs/`. This is GPU work. |
| `bench` or `bench watch` | The gum terminal for llama-bench. `bench watch` reattaches. |
| `rpc-test` | llama.cpp RPC self-test on loopback. |
| `coding-preflight PRESET` | Tool-call preflight of one llama.cpp preset. |

A completed stage means the script exited 0. The scripts say so. It does not mean a login was verified.

`engines` is opt-in. Mirai S is not built. Its kernels are CUDA-only.

### User ROCm

`rocm-user` installs AMD's TheRock ROCm 10.2.0 for gfx1151, pinned by size and SHA-256 in the script, and links `~/.local/opt/rocm` at it. Shells and user services take that as the default. The Arch 7.2.4 tree at `/opt/rocm` remains.

`llama-build.sh` builds against the user ROCm, records `BUILT_ROCM`, and keeps a build made with another ROCm under a separate directory name. The changelog records a llama.cpp comparison of 7.2.4 and 10.2.0 on strix1 with no measurable difference on the two GGUF files in that test. That sentence is the changelog's, from 25 November 2026. This edition did not rerun it.

![Figure. Terminal transcript, checked 25 November 2026 at 1:29 pm Central. Both hosts print user ROCm 10.2.0, `rocminfo` gfx1151 OK, and Strata, TensorFold, and StrixFold built. The short hashes in the figure are the ones that transcript printed. "Built" here means the check found the build. It does not mean a model was served.](assets/shot-rocm-engines.png)

### Remote desktop, without the password

`scripts/remote-desktop.sh` installs wayshare for Mac Screen Sharing and for RDP, and gliff for Hyprland-to-Hyprland over SSH. gliff is not the path from a Mac or a phone. `FLEET_RD_NETWORK=tailscale` limits wayshare to Tailscale. The default in the script comments is the LAN and Tailscale.

Both machines run without a monitor attached. wayshare cannot capture Hyprland's `FALLBACK` output. `scripts/rd-output.sh` runs before each start and leaves one output, creating a virtual headless output when no monitor is connected. The config does not pin a monitor name.

The older Mac-side wayvnc tunnel, `scripts/omarchy-vnc`, is not part of the M5 flow.

### What `up` does not finish

These stay with a person: agent logins, BIOS power-loss and wake-on-LAN settings, and a Tailscale key expiry when no API key file is present. The Strix machines are outside Build Fleet. Do not register one with `buildctl host add`. A build issued from this Mac over SSH to a Strix host is prefixed with `BUILDFLEET_LOCAL=1` for that reason.

`verify-omarchy.sh` still assumes a full fleet node, not a fresh M5. The changelog also records that strix2 had no TPM unlock yet, so a reboot of strix2 stops at the disk passphrase on the console.

Sandbox tests for boot-parameter edits:

```bash
bash tests/sandbox/run.sh
```

That suite needs Docker. It stubs hardware and sudo. It is not a substitute for `m5-check` on the machine.
