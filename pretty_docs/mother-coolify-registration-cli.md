# Mother controller-only registration

`python -m tools.mother_state register-coolify` enrolls one Coolify controller in the checkout's existing Mother private-state authority. It does not initialize blockchain accounts, generate wallets, enroll nodes, or deploy anything remotely. A new checkout can use this command before any blockchain initialization. The resulting registry is controller-only; it is not a complete blockchain identity.

The command defaults to a dry run. `--write` commits using the existing Mother bootstrap or verified successor writer, with the normal metadata, recovery manifest and stable-read checks. Incomplete registries and conflicting controller entries are refused; an identical registration is idempotent. Existing identity data is preserved. No credentials are emitted to the console or included in CLI arguments.

## Fresh controller

```powershell
python -m tools.mother_state register-coolify --network testnet --controller coolify-b --url https://coolify.example.invalid --write
```

Enter the Coolify API token at the hidden prompt. Replace the example origin with the actual origin. Optional `--server-uuid`, `--project-uuid` and `--environment-uuid` set placement hints. This offline registration does not attest the endpoint, placement or permissions; verify these through the existing observation/website harness.

## Existing registered controller in another checkout

An explicit operator-authorized import enrolls only the selected controller's URL, resolved token and placement hints in the destination registry. It does not clone the source identity, node keys, wallets, network state, recovery objects or other controllers. The source remains unchanged. The resolved token is stored using the standard private-state representation; it is a second enrollment of the same credential, not a shared registry. Only import into a checkout authorized to hold that credential. Token rotation must be coordinated separately. Supply `--runtime-state-root` if the destination is not the current checkout's `runtime/state`.

```powershell
python -m tools.mother_state register-coolify --network testnet --controller coolify-b --repo "$env:USERPROFILE\main_computer" --write
python -m tools.mother_state validate
```

`--repo` resolves the source checkout's `runtime/state/mother` using the existing verified reader. The more explicit `--from-runtime-state-root` remains supported. These options and `--url` are mutually exclusive.

The normal Mother credential authority and existing Coolify API remain in use. No new credential store or SSH transport is introduced. Registration does not send credentials over the network. For remote observations, follow the existing transport policy.
