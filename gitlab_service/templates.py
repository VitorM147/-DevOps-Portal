"""
CI/CD template generator for GitLab repositories.

Provides .gitlab-ci.yml templates based on project type.
Implements Requirement 2.6.
"""


def get_ci_template(project_type: str, ecr_repo_uri: str = "") -> str:
    """
    Generate .gitlab-ci.yml content based on project type.

    Supported types: backend, frontend, library, infra
    """
    templates = {
        "backend": _backend_template,
        "frontend": _frontend_template,
        "library": _library_template,
        "infra": _infra_template,
    }

    generator = templates.get(project_type, _backend_template)
    return generator(ecr_repo_uri)


def _backend_template(ecr_repo_uri: str) -> str:
    return f"""stages:
  - test
  - build
  - deploy

variables:
  DOCKER_BUILDKIT: "1"
  ECR_REPO: "{ecr_repo_uri or '$ECR_REPO_URI'}"

.docker_login: &docker_login
  before_script:
    - aws ecr get-login-password --region $AWS_REGION | docker login --username AWS --password-stdin $ECR_REPO

test:
  stage: test
  image: python:3.12-slim
  script:
    - pip install -r requirements.txt
    - pytest --cov --cov-report=term-missing
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
    - if: '$CI_COMMIT_BRANCH == "main"'
    - if: '$CI_COMMIT_BRANCH == "develop"'

build:
  stage: build
  image: docker:24-dind
  <<: *docker_login
  script:
    - docker build -t $ECR_REPO:$CI_COMMIT_SHORT_SHA .
    - docker push $ECR_REPO:$CI_COMMIT_SHORT_SHA
    - |
      if [ "$CI_COMMIT_BRANCH" == "develop" ]; then
        docker tag $ECR_REPO:$CI_COMMIT_SHORT_SHA $ECR_REPO:develop-latest
        docker push $ECR_REPO:develop-latest
      fi
    - |
      if [ "$CI_COMMIT_TAG" ]; then
        docker tag $ECR_REPO:$CI_COMMIT_SHORT_SHA $ECR_REPO:$CI_COMMIT_TAG
        docker push $ECR_REPO:$CI_COMMIT_TAG
      fi
  rules:
    - if: '$CI_COMMIT_BRANCH == "develop"'
    - if: '$CI_COMMIT_TAG'

deploy:
  stage: deploy
  image: alpine:latest
  script:
    - echo "Deployment handled by ArgoCD via GitOps"
    - echo "Image tag $CI_COMMIT_SHORT_SHA deployed via $GITOPS_REPO"
  rules:
    - if: '$CI_COMMIT_BRANCH == "develop"'
      when: manual
    - if: '$CI_COMMIT_TAG'
      when: manual
"""


def _frontend_template(ecr_repo_uri: str) -> str:
    return f"""stages:
  - test
  - build
  - deploy

variables:
  NODE_VERSION: "20"
  ECR_REPO: "{ecr_repo_uri or '$ECR_REPO_URI'}"

test:
  stage: test
  image: node:$NODE_VERSION-alpine
  script:
    - npm ci
    - npm run lint
    - npm run test -- --run
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
    - if: '$CI_COMMIT_BRANCH == "main"'
    - if: '$CI_COMMIT_BRANCH == "develop"'

build:
  stage: build
  image: docker:24-dind
  before_script:
    - aws ecr get-login-password --region $AWS_REGION | docker login --username AWS --password-stdin $ECR_REPO
  script:
    - docker build -t $ECR_REPO:$CI_COMMIT_SHORT_SHA .
    - docker push $ECR_REPO:$CI_COMMIT_SHORT_SHA
  rules:
    - if: '$CI_COMMIT_BRANCH == "develop"'
    - if: '$CI_COMMIT_TAG'

deploy:
  stage: deploy
  script:
    - echo "Deployment handled by ArgoCD via GitOps"
  rules:
    - if: '$CI_COMMIT_TAG'
      when: manual
"""


def _library_template(ecr_repo_uri: str) -> str:
    return """stages:
  - test
  - publish

test:
  stage: test
  image: python:3.12-slim
  script:
    - pip install -r requirements.txt
    - pytest --cov --cov-report=term-missing
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'
    - if: '$CI_COMMIT_BRANCH == "main"'

publish:
  stage: publish
  image: python:3.12-slim
  script:
    - pip install build twine
    - python -m build
    - twine upload --repository-url $PYPI_REPO dist/*
  rules:
    - if: '$CI_COMMIT_TAG'
"""


def _infra_template(ecr_repo_uri: str) -> str:
    return """stages:
  - validate
  - plan
  - apply

variables:
  TF_VERSION: "1.7"

validate:
  stage: validate
  image: hashicorp/terraform:$TF_VERSION
  script:
    - terraform init -backend=false
    - terraform validate
    - terraform fmt -check
  rules:
    - if: '$CI_PIPELINE_SOURCE == "merge_request_event"'

plan:
  stage: plan
  image: hashicorp/terraform:$TF_VERSION
  script:
    - terraform init
    - terraform plan -out=tfplan
  artifacts:
    paths:
      - tfplan
  rules:
    - if: '$CI_COMMIT_BRANCH == "main"'

apply:
  stage: apply
  image: hashicorp/terraform:$TF_VERSION
  script:
    - terraform init
    - terraform apply -auto-approve tfplan
  dependencies:
    - plan
  rules:
    - if: '$CI_COMMIT_BRANCH == "main"'
      when: manual
"""
