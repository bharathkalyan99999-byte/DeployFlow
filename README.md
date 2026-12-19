# DeployFlow

## Self-Service Kubernetes Application Deployment Platform

DeployFlow is a cloud-native web platform that simplifies application deployment to Kubernetes through a self-service dashboard.

Instead of manually creating Kubernetes resources and running `kubectl` commands, users can configure an application, choose resource requirements and replica count, deploy it, monitor its status, view pod logs, and access the deployed application from a single interface.

> **Current MVP:** DeployFlow runs locally on a Kind Kubernetes cluster and deploys any container image that serves TCP traffic on one port.

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [Architecture](#architecture)
3. [Key Features](#key-features)
4. [Technology Stack](#technology-stack)
5. [Deployment Workflow](#deployment-workflow)
6. [API Endpoints](#api-endpoints)
7. [Example Deployment](#example-deployment)
8. [Running the Project Locally](#running-the-project-locally)
9. [Docker](#docker)
10. [Project Validation](#project-validation)
11. [Current Scope](#current-scope)
12. [Future Improvements](#future-improvements)
13. [Skills Demonstrated](#skills-demonstrated)
14. [Author](#author)

---

## Project Overview

DeployFlow demonstrates how a self-service deployment workflow can be implemented using React, FastAPI, Docker, and Kubernetes.

The platform connects a web dashboard to a FastAPI backend, which uses the Kubernetes Python client to create and monitor Kubernetes resources.

### Core capabilities

- Self-service application deployment
- Custom container image and port
- CPU and memory configuration
- Replica configuration
- Environment selection
- Automatic Kubernetes Deployment creation
- Automatic Kubernetes Service creation
- Live deployment status monitoring
- Pod readiness monitoring
- Pod log retrieval
- Local application access through port forwarding
- Dockerized frontend and backend

---

## Architecture

```text
                         User
                          |
                          v
                 React Web Dashboard
                          |
                          | REST API
                          v
                   FastAPI Backend
                          |
                          | Kubernetes Python Client
                          v
                  Kind Kubernetes Cluster
                          |
                +---------+---------+
                |                   |
                v                   v
           Deployment            Service
                |
                v
          Kubernetes Pods
                |
                v
        Your Application
                |
                v
        Local Port Forward
                |
                v
             Browser
```

---

## Key Features

### Self-Service Deployment
Users configure deployments through the web dashboard without manually creating Kubernetes manifests.

### Custom Images
Deploy a public image, such as `traefik/whoami:v1.10`, or one you built yourself. You choose the image and the port it listens on. `nginx:latest` on port 80 is the default.

### Clear Failure Reasons
If a deployment cannot start, the dashboard says why, for example that the image could not be pulled or that the container keeps exiting, and shows the container logs.

A deployment is only reported as Running when every pod is on the new version and accepting connections on its port. Pods left over from the previous version do not count.

### Resource Configuration
Each deployment can specify:
- CPU requests and limits
- Memory requests and limits
- Number of replicas
- Deployment environment

### Kubernetes Automation
The FastAPI backend uses the Kubernetes Python client to create and manage:
- Kubernetes Deployments
- Kubernetes Services
- Kubernetes Pods

### Deployment Monitoring
The dashboard displays live deployment information:
- Deployment status
- Desired replicas
- Ready replicas
- Available replicas

### Pod Log Monitoring
DeployFlow retrieves logs from running Kubernetes pods and displays them directly in the dashboard.

### Application Access
After deployment, DeployFlow creates a local Kubernetes port-forward so the deployed application can be opened directly from the dashboard.

---

## Technology Stack

| Layer                  | Technologies                    |
|------------------------|---------------------------------|
| Frontend               | React, Vite, JavaScript, CSS    |
| Backend                | Python, FastAPI, Uvicorn        |
| Kubernetes Integration | Kubernetes Python Client        |
| Containerization       | Docker                          |
| Orchestration          | Kubernetes, Kind                |
| CLI                    | kubectl                         |
| Application Workload   | Any container image             |

---

## Deployment Workflow

1. User opens the DeployFlow dashboard.
2. User configures the application:
   - Application name
   - Container image and port
   - Environment
   - CPU
   - Memory
   - Replicas
3. React sends a REST API request.
4. FastAPI validates and processes the request.
5. A Kubernetes Deployment is created.
6. A Kubernetes Service is created.
7. Kubernetes schedules the Pods.
8. DeployFlow monitors deployment readiness.
9. Pod logs are retrieved.
10. A local port-forward is created.
11. User opens the deployed application.

---

## API Endpoints

| Method | Endpoint                                 | Purpose                        |
|--------|------------------------------------------|--------------------------------|
| GET    | `/`                                      | API welcome message            |
| GET    | `/health`                                | Backend health check           |
| POST   | `/deployments`                           | Create a Kubernetes deployment |
| GET    | `/deployments`                           | Retrieve deployment history    |
| GET    | `/deployments/{application_name}`        | Retrieve deployment status     |
| GET    | `/deployments/{application_name}/logs`   | Retrieve pod logs              |
| GET    | `/deployments/{application_name}/access` | Generate application access    |

---

## Example Deployment

### Request

```json
{
  "application_name": "portfolio-test",
  "environment": "development",
  "image": "traefik/whoami:v1.10",
  "container_port": 80,
  "cpu": "100m",
  "memory": "128Mi",
  "replicas": 2
}
```

### Response

```json
{
  "message": "Deployment completed successfully",
  "application_name": "portfolio-test",
  "environment": "development",
  "deployment": "created",
  "service": "created",
  "replicas": 2,
  "image": "traefik/whoami:v1.10",
  "container_port": 80
}
```

`image` and `container_port` are optional and default to `nginx:latest` and `80`.

### Deployment Monitoring

A successful deployment returns live Kubernetes information such as:

```text
Status:    Running
Desired:   2
Ready:     2
Available: 2
```

The dashboard also displays logs retrieved from both running pods.

---

## Running the Project Locally

### Prerequisites

- Node.js
- Python 3
- Docker
- kubectl
- Kind

### 1. Create the Kubernetes Cluster

```bash
kind create cluster --name deployflow
```

Verify the cluster:

```bash
kubectl --context kind-deployflow get nodes
```

### 2. Start the Backend

Open a terminal:

```bash
cd backend
pip install -r requirements.txt
python3 -m uvicorn main:app --host 127.0.0.1 --port 8000
```

The API will be available at `http://127.0.0.1:8000`.

### 3. Start the Frontend

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the dashboard in your browser at `http://localhost:5173`.

### 4. Deploy an Application

From the dashboard:

1. Enter an application name.
2. Enter the container image and the port it listens on.
3. Select an environment.
4. Configure CPU and memory.
5. Select the number of replicas.
6. Click **Deploy Application**.
7. Monitor deployment status.
8. View pod logs.
9. Open the deployed application.

### 5. Deploy an Image You Built

Build the image, then load it into the Kind cluster:

```bash
docker build -t my-app:v1 .
kind load docker-image my-app:v1 --name deployflow
```

Enter `my-app:v1` as the container image. Use a version tag and not `latest`, because Kubernetes always tries to download `latest` from a registry.

---

## Docker

DeployFlow includes Dockerfiles for both the frontend and backend.

```bash
# Build the backend
docker build -t deployflow-backend ./backend

# Build the frontend
docker build -t deployflow-frontend ./frontend
```

---

## Project Validation

The complete deployment workflow has been tested locally through the actual React dashboard.

**Tested flow:**

```text
React Dashboard
      |
      v
FastAPI Backend
      |
      v
Kubernetes Deployment
      |
      v
2 Running Pods
      |
      v
Kubernetes Service
      |
      v
Port Forward
      |
      v
Nginx Application
      |
      v
HTTP 200 OK
```

**Verified results:**

- Deployment status: Running
- Desired replicas: 2
- Ready replicas: 2
- Available replicas: 2
- Logs displayed from both Kubernetes pods
- Application access link generated

**Custom images, tested on a local Kind cluster:**

| Case                                             | Result                                         |
|--------------------------------------------------|------------------------------------------------|
| Public image (`traefik/whoami:v1.10`)            | Running, page opened through the access link   |
| Image built locally, listening on port 3000      | Running, page opened through the access link   |
| Image tag that does not exist                    | Failed, "Could not pull the image"             |
| Container that exits straight away               | Failed, "The container keeps exiting"          |
| Wrong container port                             | Never reported as Running                      |
| Broken update while the old pods are still ready | Failed, not Running                            |

The deployed Nginx application opened successfully through the generated access link and returned `HTTP/1.1 200 OK`. This validates the complete workflow from the frontend dashboard to the running Kubernetes application.

---

## Current Scope

DeployFlow is currently a local Kubernetes self-service deployment platform using Kind.

The current MVP demonstrates:
- Kubernetes automation
- REST API development
- Containerization
- Deployment monitoring
- Pod log monitoring
- Application access
- Cloud-native architecture
- Full-stack integration
- Custom container images

Current limits:
- One container and one TCP port per application
- No environment variables or secrets, so images that need them will not start
- No sign-in. The API can run any image on the cluster, so keep it on your own machine

---

## Future Improvements

- Environment variables and secrets
- User authentication and authorization
- Persistent deployment history
- Deployment rollback
- Application scaling controls
- Resource usage metrics
- Prometheus and Grafana integration
- CI/CD pipeline integration
- Multiple Kubernetes environments
- Cloud Kubernetes support (AKS, EKS, or GKE)

---

## Skills Demonstrated

- React application development
- REST API development
- Python and FastAPI
- Kubernetes
- Docker
- Container orchestration
- Kubernetes Python Client
- Infrastructure automation
- Deployment monitoring
- Application logging
- Cloud-native architecture
- Full-stack application integration

---

## Author

**Bharath Kalyan Voggu**
BTech, Computer Science and Business Systems
MSc, Computer Science and Technology with Business Development