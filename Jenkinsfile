// =====================================================================================
//  FYP - Automated, Scalable & Resilient Microservices Deployment and Monitoring
//  Student : Syed Zurriat Hussain (FA23-BCT-041)
//  Pipeline: GitHub -> Build (Docker agent) -> Unit tests -> Docker images -> DockerHub
//            -> Selenium functional tests -> Kubernetes (Minikube) -> Prometheus/Grafana
//            -> delayed cleanup
// =====================================================================================
pipeline {
    agent any

    triggers {
        githubPush()                       // GitHub webhook -> /github-webhook/
    }

    parameters {
        string(name: 'APP_VERSION', defaultValue: 'v1', description: 'Version label shown by the services (used for the rolling-update demo)')
        string(name: 'CLEANUP_DELAY_MINUTES', defaultValue: '20', description: 'Minutes to wait before cleanup (time for verification)')
        booleanParam(name: 'RUN_CLEANUP', defaultValue: true, description: 'Remove all application & monitoring resources at the end')
    }

    options {
        timestamps()
        skipStagesAfterUnstable()          // failed/unstable tests stop all later stages
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '15'))
        timeout(time: 120, unit: 'MINUTES')
    }

    environment {
        DOCKERHUB_USER   = 'aliraza121'                      // DockerHub namespace for the images
        DOCKERHUB_CREDS  = 'dockerhub-creds'                // Jenkins credential id (username + access token)
        IMAGE_TAG        = "${env.BUILD_NUMBER}"
        SERVICES         = 'user-service product-service order-service frontend'
        COMPOSE_PROJECT  = "fyp-func-${env.BUILD_NUMBER}"
        K8S_NAMESPACE    = 'fyp'
        MON_NAMESPACE    = 'monitoring'
    }

    stages {

        // ------------------------------------------------------------------ 1
        stage('Code Fetch') {
            steps {
                checkout scm
                sh '''
                    echo "================ REPOSITORY INFORMATION ================"
                    echo "Repository URL : $(git config --get remote.origin.url)"
                    echo "Branch         : ${GIT_BRANCH:-$(git rev-parse --abbrev-ref HEAD)}"
                    echo "Commit         : $(git rev-parse HEAD)"
                    echo "Author         : $(git log -1 --pretty=format:'%an <%ae>')"
                    echo "Message        : $(git log -1 --pretty=format:'%s')"
                    echo "Committed at   : $(git log -1 --pretty=format:'%cd')"
                    echo "---------------- Checkout status ----------------"
                    git status
                    echo "---------------- Recent commits -----------------"
                    git log --oneline -5
                    echo "---------------- Source tree --------------------"
                    ls -la services k8s monitoring
                '''
            }
        }

        // ------------------------------------------------------------------ 2
        stage('Code Build') {
            steps {
                script {
                    // Each microservice is built in parallel inside a python:3.12 Docker build agent
                    def builds = [:]
                    env.SERVICES.split().each { svc ->
                        builds[svc] = {
                            docker.image('python:3.12-slim').inside('-e HOME=/tmp -e PIP_CACHE_DIR=/tmp/pip-cache') {
                                dir("services/${svc}") {
                                    sh """
                                        echo "### Building ${svc} with \$(python --version)"
                                        python -m venv .venv
                                        . .venv/bin/activate
                                        pip install --quiet --upgrade pip
                                        pip install --quiet -r requirements-dev.txt
                                        pip check
                                        python -m compileall -q app.py
                                        python -c "import app; print('${svc}: import OK')"
                                    """
                                }
                            }
                        }
                    }
                    parallel builds
                }
            }
            post {
                failure { echo 'BUILD FAILED - all following stages are skipped.' }
            }
        }

        // ------------------------------------------------------------------ 3
        stage('Unit Testing') {
            steps {
                sh 'mkdir -p reports'
                script {
                    def tests = [:]
                    env.SERVICES.split().each { svc ->
                        tests[svc] = {
                            docker.image('python:3.12-slim').inside('-e HOME=/tmp') {
                                dir("services/${svc}") {
                                    sh """
                                        . .venv/bin/activate
                                        pytest -v -p no:cacheprovider \
                                          --junitxml=${WORKSPACE}/reports/unit-${svc}.xml \
                                          --cov=app --cov-report=term --cov-report=xml:${WORKSPACE}/reports/coverage-${svc}.xml
                                    """
                                }
                            }
                        }
                    }
                    parallel tests
                }
            }
            post {
                always {
                    junit testResults: 'reports/unit-*.xml', allowEmptyResults: false
                    archiveArtifacts artifacts: 'reports/coverage-*.xml', allowEmptyArchive: true
                }
                failure { echo 'UNIT TESTS FAILED - images will NOT be built or deployed.' }
            }
        }

        // ------------------------------------------------------------------ 4
        stage('Docker Image Creation') {
            steps {
                script {
                    docker.withRegistry('https://index.docker.io/v1/', env.DOCKERHUB_CREDS) {
                        env.SERVICES.split().each { svc ->
                            def image = docker.build(
                                "${env.DOCKERHUB_USER}/fyp-${svc}:${env.IMAGE_TAG}",
                                "--label org.opencontainers.image.revision=${env.GIT_COMMIT} --label fyp.build=${env.BUILD_NUMBER} services/${svc}")
                            image.push()              // :<build number>
                            image.push('latest')      // :latest
                        }
                    }
                }
                sh 'docker images --filter "reference=${DOCKERHUB_USER}/fyp-*" --format "table {{.Repository}}\\t{{.Tag}}\\t{{.ID}}\\t{{.Size}}"'
            }
        }

        // ------------------------------------------------------------------ 5
        stage('Functional Testing (Selenium)') {
            environment {
                IMAGE_PREFIX  = "${env.DOCKERHUB_USER}"
                FRONTEND_PORT = '8081'
            }
            steps {
                sh '''
                    mkdir -p reports/screenshots
                    docker compose -p $COMPOSE_PROJECT up -d postgres user-service product-service order-service frontend selenium
                    docker compose -p $COMPOSE_PROJECT build functional-tests
                    docker compose -p $COMPOSE_PROJECT ps
                    docker compose -p $COMPOSE_PROJECT run --rm --user $(id -u):$(id -g) functional-tests
                '''
            }
            post {
                always {
                    junit testResults: 'reports/functional-results.xml', allowEmptyResults: true
                    publishHTML(target: [reportName: 'Selenium Functional Test Report', reportDir: 'reports',
                                         reportFiles: 'functional-report.html', keepAll: true,
                                         alwaysLinkToLastBuild: true, allowMissing: true])
                    archiveArtifacts artifacts: 'reports/screenshots/**/*.png', allowEmptyArchive: true
                    sh 'docker compose -p $COMPOSE_PROJECT logs --no-color > reports/functional-stack.log 2>&1 || true'
                    sh 'docker compose -p $COMPOSE_PROJECT down -v --remove-orphans || true'
                }
                failure { echo 'FUNCTIONAL TESTS FAILED - deployment to Kubernetes is skipped. See screenshots.' }
            }
        }

        // ------------------------------------------------------------------ 6
        stage('Kubernetes Deployment') {
            steps {
                sh '''
                    echo "### Minikube cluster"
                    minikube status
                    minikube addons enable metrics-server
                    kubectl get nodes -o wide

                    echo "### Rendering manifests (image tag ${IMAGE_TAG}, version ${APP_VERSION})"
                    rm -rf k8s-rendered && mkdir k8s-rendered
                    for f in k8s/*.yaml; do
                      sed -e "s|__DOCKERHUB_USER__|${DOCKERHUB_USER}|g" \
                          -e "s|__IMAGE_TAG__|${IMAGE_TAG}|g" \
                          -e "s|__APP_VERSION__|${APP_VERSION}|g" "$f" > "k8s-rendered/$(basename $f)"
                    done
                    grep -h "image:" k8s-rendered/*.yaml

                    kubectl apply -f k8s-rendered/
                    kubectl -n $K8S_NAMESPACE annotate deployment --all \
                        kubernetes.io/change-cause="Jenkins build #${BUILD_NUMBER} (image tag ${IMAGE_TAG}, ${APP_VERSION})" --overwrite

                    for d in postgres user-service product-service order-service frontend; do
                      kubectl -n $K8S_NAMESPACE rollout status deployment/$d --timeout=300s
                    done
                    kubectl -n $K8S_NAMESPACE get deploy,rs,pods,svc,hpa,pvc -o wide
                    kubectl get pv
                '''
            }
        }

        // ------------------------------------------------------------------ 7
        stage('Verify Deployment') {
            steps {
                sh '''
                    APP_URL="http://$(minikube ip):30080"
                    echo "Application URL: $APP_URL"
                    for i in $(seq 1 30); do
                      curl -sf "$APP_URL/api/status" && break
                      echo "waiting for application ($i)..."; sleep 5
                    done
                    echo; echo "### Aggregated service status"
                    curl -sf "$APP_URL/api/status"
                    echo; echo "### Products served through frontend -> product-service -> PostgreSQL"
                    curl -sf "$APP_URL/" | grep -c 'class="product-row"'
                '''
            }
        }

        // ------------------------------------------------------------------ 8
        stage('Monitoring (Prometheus & Grafana)') {
            steps {
                sh '''
                    helm repo add prometheus-community https://prometheus-community.github.io/helm-charts || true
                    helm repo update
                    helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
                        --namespace $MON_NAMESPACE --create-namespace \
                        -f monitoring/values.yaml --wait --timeout 15m
                    kubectl apply -f monitoring/servicemonitor.yaml \
                                  -f monitoring/alert-rules.yaml \
                                  -f monitoring/grafana-dashboard-configmap.yaml
                    kubectl -n $MON_NAMESPACE get pods,svc
                    echo "Prometheus : http://$(minikube ip):30090"
                    echo "Grafana    : http://$(minikube ip):30300  (dashboard: ShopLite Microservices - FYP Monitoring)"
                '''
            }
        }

        // ------------------------------------------------------------------ 9
        stage('Cleanup') {
            when { expression { return params.RUN_CLEANUP } }
            steps {
                echo "Waiting ${params.CLEANUP_DELAY_MINUTES} minute(s) so the application and dashboards can be verified..."
                sleep(time: params.CLEANUP_DELAY_MINUTES.toInteger(), unit: 'MINUTES')
                sh '''
                    echo "### Removing Kubernetes application resources"
                    kubectl delete -f k8s-rendered/20-hpa.yaml --ignore-not-found
                    kubectl delete -f k8s-rendered/ --ignore-not-found --wait=true
                    kubectl delete pv postgres-pv --ignore-not-found
                    minikube ssh -- sudo rm -rf /data/fyp-postgres || true

                    echo "### Removing Prometheus & Grafana"
                    kubectl delete -f monitoring/servicemonitor.yaml -f monitoring/alert-rules.yaml \
                                   -f monitoring/grafana-dashboard-configmap.yaml --ignore-not-found || true
                    # delete operator-managed instances while the operator is still running (it owns their finalizers)
                    kubectl -n $MON_NAMESPACE delete prometheus,alertmanager --all --ignore-not-found --timeout=120s || true
                    helm uninstall monitoring -n $MON_NAMESPACE --wait --timeout 5m || true
                    # safety net: release any finalizer left behind so the namespace can terminate
                    for r in $(kubectl -n $MON_NAMESPACE get prometheus,alertmanager -o name 2>/dev/null); do
                      kubectl -n $MON_NAMESPACE patch $r --type=merge -p '{"metadata":{"finalizers":[]}}' || true
                    done
                    kubectl delete namespace $MON_NAMESPACE --ignore-not-found --timeout=180s || true
                    kubectl get crd -o name | grep monitoring.coreos.com | xargs -r kubectl delete
                    kubectl -n kube-system delete svc monitoring-kube-prometheus-kubelet --ignore-not-found

                    echo "### Removing Docker containers and images"
                    docker compose -p $COMPOSE_PROJECT down -v --remove-orphans || true
                    for s in $SERVICES; do
                      docker ps -aq --filter "ancestor=${DOCKERHUB_USER}/fyp-$s:${IMAGE_TAG}" | xargs -r docker rm -f
                      docker images -q "${DOCKERHUB_USER}/fyp-$s" | sort -u | xargs -r docker rmi -f
                    done
                    docker images --format '{{.Repository}}:{{.Tag}}' | grep -E '^fyp-func-[0-9]+-functional-tests' | xargs -r docker rmi -f
                    docker image prune -f

                    echo "### Remaining resources"
                    kubectl get all -A | grep -E "fyp|monitoring" || echo "No application/monitoring resources left"
                    docker images | grep fyp- || echo "No application images left"
                '''
            }
        }
    }

    post {
        success { echo "Pipeline #${env.BUILD_NUMBER} completed successfully." }
        failure { echo "Pipeline #${env.BUILD_NUMBER} FAILED - check the stage logs above." }
        always  { sh 'docker compose -p $COMPOSE_PROJECT down -v --remove-orphans >/dev/null 2>&1 || true' }
    }
}
