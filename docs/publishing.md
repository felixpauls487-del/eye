# Publishing to PyPI

The [workflow](../.github/workflows/publish.yml) uploads the five wheels of each published release, so that people can install eye with `uv tool install eye-web-cli`. It is off until the owner finishes these steps once. No password or token is stored on GitHub: PyPI trusts this repository directly.

1. Create an account on [pypi.org](https://pypi.org/account/register/) and turn on two-factor authentication.
2. Open [Publishing](https://pypi.org/manage/account/publishing/) in the account and add a pending GitHub publisher:

   | Field | Value |
   | --- | --- |
   | PyPI project name | `eye-web-cli` |
   | Owner | `felixpauls487-del` |
   | Repository name | `eye` |
   | Workflow name | `publish.yml` |
   | Environment name | `pypi` |

3. On GitHub open Settings, Environments and create the environment `pypi`. Add yourself as a required reviewer to confirm every upload by hand.
4. On GitHub open Settings, Secrets and variables, Actions, Variables and add the repository variable `PYPI_PUBLISH` with the value `true`. A variable inside the environment does not work, because GitHub reads the condition first.
5. Upload the current release: open Actions, **publish to PyPI**, Run workflow, and enter its tag, such as `v0.7.5`. Later releases start the upload themselves.

A version on PyPI cannot be replaced, only withdrawn. The workflow compares the checksums from the release first and skips files that are already there.

## По-русски

1. Зарегистрируйтесь на [pypi.org](https://pypi.org/account/register/) и включите двухфакторный вход.
2. В разделе [Publishing](https://pypi.org/manage/account/publishing/) добавьте издателя GitHub со значениями из таблицы выше.
3. На GitHub в Settings, Environments создайте окружение `pypi` и добавьте себя в обязательные проверяющие, чтобы подтверждать каждую загрузку.
4. В Settings, Secrets and variables, Actions, Variables создайте переменную репозитория `PYPI_PUBLISH` со значением `true`. Переменная внутри окружения не подойдёт: GitHub читает условие раньше.
5. В Actions откройте **publish to PyPI**, нажмите Run workflow и введите тег, например `v0.7.5`. Следующие выпуски загрузятся сами.

Заменить версию на PyPI нельзя, можно только отозвать.
