# Ansible Fabric

Network infrastructure automation project for managing **Cisco Nexus (NX-OS)**, **Cisco Catalyst switches (IOS-XE)**, and **Cisco Routers (IOS-XE / IOS)** using Ansible.

## Project Structure

```text
ansible-fabric/
├── ansible.cfg                  # Ansible defaults & persistent connection tuning
├── inventory/
│   ├── hosts                    # Inventory grouped by platform & wave (nexus, catalyst, routers)
│   └── group_vars/              # Global, OS-specific, and platform firmware variables
├── playbooks/
│   ├── site.yml                 # Master playbook
│   ├── common.yml               # Common configuration (SNMP, NTP, TACACS+, DNS, Syslog, SSH)
│   ├── software.yml             # Bulk firmware distribution & OS upgrades (batched via serial)
│   └── pre_post_checks.yml      # Standalone pre/post operational checks & config backups
├── collections/
│   └── requirements.yml         # Required Ansible collections (cisco.ios, cisco.nxos, etc.)
├── roles/
│   ├── pre_post_checks/         # Config backup, pre/post CLI snapshots & interface-drop checks
│   ├── common/                  # Modular common services & hardening for IOS-XE and NX-OS
│   └── software/                # Preflight, SCP image copy, MD5 verify, install/boot & verify
└── images/                      # Place .bin firmware images here for distribution
```

## Prerequisites

Install required Ansible collections:

```bash
ansible-galaxy collection install -r collections/requirements.yml
```

Specify device credentials when running playbooks using `-u` (username), `-k` (SSH password prompt), and `-K` (enable password prompt if required):

```bash
ansible-playbook playbooks/common.yml -u netadmin -k -K
```

Alternatively, pass credentials via extra vars (`-e`) or store them in a gitignored encrypted vault file (`*vault*.yml`):

```bash
ansible-playbook playbooks/common.yml -e "ansible_user=netadmin ansible_password=your-password"
```

### Environment Variables

```bash
# FTP (software.yml)
export FTP_SERVER="ftp.example.com"
export FTP_PATH=""
export FTP_USER="ftpuser"
export FTP_PASSWORD="your-ftp-password"

# Common config secrets & metadata (common.yml)
export SNMP_RO_COMMUNITY="your-ro-community"
export SNMPV3_AUTH_PASS="your-v3-auth-pass"
export SNMPV3_PRIV_PASS="your-v3-priv-pass"
export TACACS_KEY="your-tacacs-key"
export SNMP_LOCATION="DC1 - Core Infrastructure"
export SNMP_CONTACT="noc@example.com"

# Optional AI check (only runs with --tags ai_check)
export AI_API_URL="https://api.openai.com/v1/chat/completions"
export AI_API_KEY="your-api-key"
export AI_MODEL="gpt-4o-mini"
```

## Common Usage Examples

### 1. Configuration (with Pre/Post Checks)

Apply global configs across the entire fabric (override server lists like `dns_servers`, `ntp_servers`, `syslog_servers`, `tacacs_servers` in a gitignored `local_vars.yml` or AWX Extra Vars):

```bash
ansible-playbook playbooks/common.yml -u netadmin -k -e @local_vars.yml
```

Apply only **NTP** and **SNMP** to **Nexus** switches:

```bash
ansible-playbook playbooks/common.yml -l nexus --tags "pre_checks,ntp,snmp,post_checks"
```

Apply only **TACACS+**, **DNS**, and **Syslog** to **Catalyst** switches and **Routers** (dry-run):

```bash
ansible-playbook playbooks/common.yml -l "catalyst:routers" --tags "tacacs,dns,syslog" --check --diff
```

### 2. Bulk Firmware Distribution & Code Upgrades

Images are downloaded directly from FTP using the layout `ftp://<user>:<password>@<FTP_SERVER>[/<FTP_PATH>]/{Routers|Switches}/{Model}/{Image}`:
- **Nexus (`N9K...`):** `Switches/N9000/<image>`
- **Catalyst (`C9300...`, `C9500...`):** `Switches/C9300/<image>`, `Switches/C9500/<image>`
- **Routers (`C8300...`, `C8400...`, `C8500...`, `ISR4431...`):** `Routers/8300/<image>`, `Routers/8400/<image>`, `Routers/8500/<image>`, `Routers/4431/<image>`

Stage/copy firmware images only (no reload) using a per-change inventory (`inventory/CHG0012345`, gitignored) with `wave_1` and `wave_2` defined:

```bash
cp inventory/hosts inventory/CHG0012345
ansible-playbook playbooks/software.yml -i inventory/CHG0012345 --tags "preflight,distribute" -u netadmin -k -e "change_id=CHG0012345 firmware_copy_only=true"
```

Run upgrade on `wave_1`, verify health and traffic, then run `wave_2`:

```bash
ansible-playbook playbooks/software.yml -i inventory/CHG0012345 -l wave_1 -u netadmin -k -e "change_id=CHG0012345"
ansible-playbook playbooks/software.yml -i inventory/CHG0012345 -l wave_2 -u netadmin -k -e "change_id=CHG0012345"
```

Run batched upgrade (2 devices at a time — **requires downtime / maintenance window**, since both devices reload simultaneously):

```bash
ansible-playbook playbooks/software.yml -l catalyst -u netadmin -k -e "upgrade_batch_size=2"
```

### 3. Standalone Pre/Post Checks, Backups & AI Review

```bash
ansible-playbook playbooks/pre_post_checks.yml -i inventory/CHG0012345 --tags "backup,pre_checks" -u netadmin -k -e "change_id=CHG0012345"
ansible-playbook playbooks/pre_post_checks.yml -i inventory/CHG0012345 --tags "post_checks,ai_check" -u netadmin -k -e "change_id=CHG0012345"
ansible-playbook playbooks/pre_post_checks.yml -i inventory/CHG0012345 --tags "ai_check" -e "change_id=CHG0012345"
```

## AWX / Ansible Automation Platform (AAP) Setup

This repository is ready for both CLI console runs and AWX/AAP:

1. **Project:** Point AWX to this Git repository. AWX will automatically detect `collections/requirements.yml` and all playbooks under `playbooks/`.
2. **Inventory:** Create an Inventory with a **Sourced from a Project** source pointing to `inventory/hosts`.
3. **Credentials:**
   - Attach a **Machine** or **Network** Credential with **Prompt on launch** enabled for SSH/enable credentials.
   - For FTP image downloads, attach an **AWX Custom Credential** injecting `FTP_SERVER`, `FTP_PATH`, `FTP_USER`, and `FTP_PASSWORD` as environment variables (with `FTP_PASSWORD` marked secret). Do not store credentials or server IPs in `group_vars/` or `defaults/`.
   - For optional AI snapshot checks (`--tags ai_check`), attach an **AWX Custom Credential** injecting `AI_API_URL`, `AI_API_KEY` (or `AI_API_TOKEN`), and `AI_MODEL` (with `AI_API_KEY` marked secret).
4. **Job Templates:**
   - **Common:** `playbooks/common.yml` (Prompt on launch: **Limit**, Survey: `change_id`)
   - **Software Upgrade:** `playbooks/software.yml` (Prompt on launch: **Limit** e.g. `nexus:&wave_1`, Survey: `change_id`, `target_os_version`, `target_image_filename`, `target_image_md5`, `firmware_copy_only`, `upgrade_batch_size`, `nxos_exit_maintenance_mode`)
   - **Pre/Post Checks:** `playbooks/pre_post_checks.yml` (Prompt on launch: **Limit**, **Tags**: `backup` / `pre_checks` / `post_checks` / `ai_check`, Survey: `change_id`)
5. **Persistent Storage (Optional):** In AWX Execution Environments, `backups/`, `reports/`, and `images/` default to paths inside the ephemeral job container. Mount a persistent volume or override `fabric_backup_dir`, `fabric_report_dir`, and `fabric_image_dir` in Extra Variables if needed.

## Available Tags

| Category | Tags |
| :--- | :--- |
| **Pre/Post & Backup** | `pre_checks`, `post_checks`, `pre_post`, `backup`, `report`, `ai_check` |
| **Common** | `common`, `dns`, `ntp`, `syslog`, `snmp`, `tacacs`, `aaa`, `ssh`, `banner`, `hardening`, `save` |
| **Firmware** | `firmware`, `preflight`, `distribute`, `image_copy`, `verify_image`, `upgrade`, `set_boot`, `reload`, `verify` |
