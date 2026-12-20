#!/usr/bin/env bash
# One-time provisioning of the AWS EC2 host (Ubuntu 24.04, m7i-flex.large 2 vCPU/8 GB, 30 GB gp3):
# Jenkins + Docker + kubectl + Minikube + Helm + Locust. Run as the default 'ubuntu' user.
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

# --- 4 GB swap: 8 GB RAM is shared by Jenkins, Docker builds, Minikube and Prometheus
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi

sudo rm -f /etc/apt/sources.list.d/jenkins.list   # make re-runs idempotent
sudo apt-get update -y
sudo apt-get install -y fontconfig openjdk-21-jre-headless curl git unzip conntrack python3-pip python3-venv jq

# --- Docker Engine + compose plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu

# --- Jenkins LTS
sudo wget -O /etc/apt/keyrings/jenkins-keyring.asc https://pkg.jenkins.io/debian-stable/jenkins.io-2026.key
echo "deb [signed-by=/etc/apt/keyrings/jenkins-keyring.asc] https://pkg.jenkins.io/debian-stable binary/" \
  | sudo tee /etc/apt/sources.list.d/jenkins.list >/dev/null
sudo apt-get update -y && sudo apt-get install -y jenkins
sudo usermod -aG docker jenkins

# --- kubectl, Minikube, Helm
curl -fsSLo /tmp/kubectl "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
sudo install -m 0755 /tmp/kubectl /usr/local/bin/kubectl
curl -fsSLo /tmp/minikube https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64
sudo install -m 0755 /tmp/minikube /usr/local/bin/minikube
curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

# --- Locust (load testing)
sudo pip3 install --break-system-packages --ignore-installed locust==2.32.4

sudo systemctl restart docker
sudo systemctl enable --now jenkins

# --- Minikube cluster owned by the jenkins user (so the pipeline can use kubectl directly)
sudo -u jenkins -H minikube start --driver=docker --cpus=2 --memory=5632mb --disk-size=15g --kubernetes-version=stable
sudo -u jenkins -H minikube addons enable metrics-server
sudo -u jenkins -H kubectl get nodes

# allow the ubuntu user to use the same cluster for demos
mkdir -p ~/.kube && sudo cp /var/lib/jenkins/.kube/config ~/.kube/config && sudo chown -R ubuntu ~/.kube
sudo systemctl restart jenkins   # pick up docker group membership
echo "Jenkins initial admin password: $(sudo cat /var/lib/jenkins/secrets/initialAdminPassword)"
