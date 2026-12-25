
To release a new version of gvc:

1. Prepare a release commit

> Prepare a release commit for the next release - v1.2.0 - in the same style as `git show v1.1.0`

2. Verify that CI passes

3. Tag the release commit, and push the tag

```
git tag v1.2.0
git push origin v1.2.0
```

4. Build and publish to PyPI

```
poetry build --clean
poetry publish
```
