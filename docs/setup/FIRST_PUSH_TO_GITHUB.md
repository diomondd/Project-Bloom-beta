# Первый push в Project-Bloom-beta

Архив содержит готовое дерево файлов Draft 0.8. Чтобы загрузить его в пустой репозиторий `https://github.com/diomondd/Project-Bloom-beta`:

1. Распакуйте архив в отдельную папку `Project-Bloom-beta`.
2. Откройте терминал в этой папке.
3. Выполните команды:

```bash
git init -b main
git remote add origin https://github.com/diomondd/Project-Bloom-beta.git
git add -A
git commit -m "chore: initialize Project Bloom 2.6 Draft 0.8"
git push -u origin main
```

После push откройте вкладку **Actions** в GitHub. Workflow `Android storage probe` должен запустить Python reference suites, Flutter analyze/tests, release APK build и Android emulator integration test.

Если Git сообщит, что `origin` уже существует, проверьте его командой `git remote -v`; не добавляйте второй remote с тем же именем. Поскольку репозиторий сейчас пустой, обычный первый push в `main` не должен требовать force push.
