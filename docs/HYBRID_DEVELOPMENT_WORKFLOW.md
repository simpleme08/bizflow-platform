# Hybrid development workflow (work PC + home PC)

## Source of truth

GitHub repository: `simpleme08/bizflow-platform`.

GitHub is the shared source of truth for source code and review history. Each computer has its own working copy, Python virtual environment, local environment file, and (when using SQLite) local database. Do not try to synchronize local runtime files or secrets.

## One-time setup on EACH Windows computer

1. Install Git, Python compatible with the repository requirements, and Visual Studio Code.
2. Clone the repository:
   ```powershell
   cd $HOME\Documents
   git clone https://github.com/simpleme08/bizflow-platform.git
   cd bizflow-platform
   ```
3. Create that computer's virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```
4. Create a local `.env` from `.env.example` and configure only the values needed for local development. Never copy real production secrets into a local file.
5. Run the documented local checks:
   ```powershell
   python manage.py migrate
   python manage.py check
   python manage.py test
   ```
6. Start Django:
   ```powershell
   python manage.py runserver
   ```

If the repository already exists on a computer, do not clone over it. First inspect `git status`, preserve any uncommitted work, then fetch and update safely.

## Start-of-session routine

Run this on whichever computer you are using:

```powershell
git status
git fetch origin
git switch main
git pull --ff-only origin main
git switch -c feat/<short-task-name>
```

Choose a unique branch name for the task. If you are resuming an existing task, switch to its existing branch and pull it instead of creating a new one.

## End-of-session / switching computers

Before leaving a computer:

```powershell
git status
git add <only-the-files-for-this-task>
git commit -m "Short description of the change"
git push -u origin <your-branch>
```

On the other computer:

```powershell
git fetch origin
git switch <your-branch>
git pull --ff-only
```

If work is not ready to commit, either leave it on that computer or use a carefully reviewed local stash. Do not assume uncommitted files will appear on the other PC.

## Two-computer concurrency rules

- Never edit the same branch simultaneously from both computers.
- For separate tasks, create separate branches from an up-to-date `main`; submit separate pull requests.
- Merge via pull request only after review and required checks.
- After a pull request is merged, both computers return to `main`, pull the latest commit, and create a fresh branch.
- If Git reports a conflict, stop and resolve it deliberately. Do not use force-push or discard changes to make the warning disappear.

## Pull request definition of done

A pull request must state:
- problem and intended behavior;
- scope and files/modules changed;
- tests added or updated;
- exact commands run and their observed results;
- migration, tenant-isolation, permission, privacy, and rollback implications where relevant;
- manual staging verification still required.

CI is a useful gate, not proof that every browser flow or external integration works. Critical flows still need staging verification.

## Render and environment boundaries

- Local development is isolated per computer.
- GitHub is the code source; Render staging is the shared demo environment.
- Production is separate and remains locked until the documented release gates pass.
- Never change a Render service's branch, environment variables, database, or deployment settings as part of routine PC synchronization.
- Confirm the target service and branch before any staging deploy. Do not deploy to the production service.
- Keep local secrets in local `.env` files and hosted secrets in Render/Supabase secret settings. Never commit or share them.

## Minimal tools

Required on both computers: Git, Python, and VS Code. GitHub Desktop is optional. Docker, Node.js, and extra AI coding tools are not required unless a specific project task needs them.
