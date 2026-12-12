# Team conventions

## Branches

During the model-building phase, all model work goes into the shared `models` branch. Branch each model task from `models` and open its pull request into `models`, not `main`.

The models span multiple apps. For example, Dev 2's `Booking` model depends on Dev 1's `Accommodation`. Keeping this work on `models` lets those cross-app references be incomplete temporarily without breaking `main`. CI may fail on pull requests into `models` while model work is in progress; this is expected.

After all model work is complete, the team leader generates the migrations once, checks that CI passes, and merges the complete set into `main`. This avoids conflicting migrations. Merge the models work on 21 December, then delete the temporary `models` branch.

After the models branch is deleted, branch all new feature work from `main` using `feature/<module>`, for example `feature/properties` or `feature/accounts`.

Alternatively, the team may skip the shared `models` branch and merge model pull requests directly into `main` in dependency order: properties, then students and bookings, then agreements and finance. Each developer must wait for the preceding work to merge.

## Commits

Use short, specific commit messages beginning with a verb, for example:

- `Add property availability service`
- `Fix booking validation`
- `Update student application view`

## Pull requests

During the model-building phase, open pull requests into `models`; afterward, open pull requests into `main`. Request review from another team member before merging.

Only the team leader merges migrations and migration-related changes.
