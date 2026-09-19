# GitHub setup

권장 기본 branch 이름은 `main`입니다.

첫 정리에서는 이 프로젝트 전체를 `main`에 올리고, 이후 새 기능을 개발할 때만 `feature/...` branch를 만드는 방식이 간단합니다.

예:

```bash
git switch -c feature/graph-analysis
```

기능이 안정화되면 `main`에 merge합니다.
