from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from kubernetes import client, config
from kubernetes.client.exceptions import ApiException
from datetime import datetime
import json
import subprocess
import socket


app = FastAPI(
    title="DeployFlow API",
    description="Self-Service Application Deployment Platform",
    version="0.6.0"
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Temporary in-memory deployment history
deployment_history = []

# Local Kubernetes port-forward processes
port_forward_processes = {}


# Kubernetes Service names: lowercase letters, numbers and hyphens
APP_NAME_PATTERN = r"^[a-z]([-a-z0-9]{0,61}[a-z0-9])?$"

# [registry[:port]/]repository[:tag][@sha256:digest]
IMAGE_PATTERN = (
    r"^([A-Za-z0-9.-]+(:[0-9]+)?/)?"
    r"[a-z0-9]+([._-]+[a-z0-9]+)*(/[a-z0-9]+([._-]+[a-z0-9]+)*)*"
    r"(:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?"
    r"(@sha256:[a-f0-9]{64})?$"
)

# Reasons Kubernetes gives when a container will not start without a change
FAILURE_REASONS = {
    "ImagePullBackOff": "Could not pull the image",
    "InvalidImageName": "The image name is not valid",
    "CrashLoopBackOff": "The container keeps exiting after it starts",
    "CreateContainerConfigError": "The container configuration is not valid",
    "CreateContainerError": "The container could not be created",
    "RunContainerError": "The container could not be started",
}


class DeploymentRequest(BaseModel):
    application_name: str = Field(pattern=APP_NAME_PATTERN)
    environment: str
    image: str = Field(
        default="nginx:latest",
        max_length=255,
        pattern=IMAGE_PATTERN
    )
    container_port: int = Field(default=80, ge=1, le=65535)
    cpu: str
    memory: str
    replicas: int = Field(ge=1, le=10)


def kubernetes_error(e: ApiException) -> HTTPException:
    """Turn a Kubernetes API error into a message the dashboard can show."""

    try:
        message = json.loads(e.body)["message"]
    except (TypeError, ValueError, KeyError):
        message = "Kubernetes rejected the request"

    rejected = e.status in (400, 403, 422)

    return HTTPException(status_code=400 if rejected else 502, detail=message)


def stop_port_forward(application_name: str):
    existing = port_forward_processes.pop(application_name, None)

    if existing and existing["process"].poll() is None:
        existing["process"].terminate()
        existing["process"].wait(timeout=5)


def find_failure(deployment):
    """Explain why the newest version of a deployment is not starting."""

    revision_key = "deployment.kubernetes.io/revision"
    revision = (deployment.metadata.annotations or {}).get(revision_key)
    selector = f"app={deployment.metadata.name}"

    replica_sets = client.AppsV1Api().list_namespaced_replica_set(
        namespace="default",
        label_selector=selector
    )

    # Pods left over from the previous version must not affect the result
    current = {
        rs.metadata.name
        for rs in replica_sets.items
        if (rs.metadata.annotations or {}).get(revision_key) == revision
    }

    pods = client.CoreV1Api().list_namespaced_pod(
        namespace="default",
        label_selector=selector
    )

    for pod in pods.items:
        owners = {o.name for o in pod.metadata.owner_references or []}

        if not owners & current:
            continue

        for container in pod.status.container_statuses or []:
            waiting = container.state.waiting if container.state else None

            if waiting and waiting.reason in FAILURE_REASONS:
                return f"{FAILURE_REASONS[waiting.reason]} ({container.image})"

    return None


@app.get("/")
def home():
    return {
        "message": "Welcome to DeployFlow API"
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


@app.post("/deployments")
def create_deployment(deployment: DeploymentRequest):

    # Connect to the local Kind cluster
    config.load_kube_config(context="kind-deployflow")

    apps_v1 = client.AppsV1Api()
    core_v1 = client.CoreV1Api()

    # Kubernetes Deployment
    deployment_spec = client.V1Deployment(
        metadata=client.V1ObjectMeta(
            name=deployment.application_name,
            labels={
                "app": deployment.application_name,
                "environment": deployment.environment
            }
        ),
        spec=client.V1DeploymentSpec(
            replicas=deployment.replicas,
            selector=client.V1LabelSelector(
                match_labels={
                    "app": deployment.application_name
                }
            ),
            template=client.V1PodTemplateSpec(
                metadata=client.V1ObjectMeta(
                    labels={
                        "app": deployment.application_name,
                        "environment": deployment.environment
                    }
                ),
                spec=client.V1PodSpec(
                    containers=[
                        client.V1Container(
                            name=deployment.application_name,
                            image=deployment.image,
                            ports=[
                                client.V1ContainerPort(
                                    container_port=deployment.container_port
                                )
                            ],
                            # Ready means the app accepts connections,
                            # not only that the container has started
                            readiness_probe=client.V1Probe(
                                tcp_socket=client.V1TCPSocketAction(
                                    port=deployment.container_port
                                ),
                                period_seconds=2
                            ),
                            resources=client.V1ResourceRequirements(
                                requests={
                                    "cpu": deployment.cpu,
                                    "memory": deployment.memory
                                },
                                limits={
                                    "cpu": deployment.cpu,
                                    "memory": deployment.memory
                                }
                            )
                        )
                    ]
                )
            )
        )
    )

    # Create or update Deployment
    try:
        apps_v1.create_namespaced_deployment(
            namespace="default",
            body=deployment_spec
        )
        deployment_action = "created"

    except ApiException as e:
        if e.status == 409:
            apps_v1.replace_namespaced_deployment(
                name=deployment.application_name,
                namespace="default",
                body=deployment_spec
            )
            deployment_action = "updated"
        else:
            raise kubernetes_error(e)

    # Kubernetes Service
    service_spec = client.V1Service(
        metadata=client.V1ObjectMeta(
            name=deployment.application_name
        ),
        spec=client.V1ServiceSpec(
            selector={
                "app": deployment.application_name
            },
            ports=[
                client.V1ServicePort(
                    protocol="TCP",
                    port=80,
                    target_port=deployment.container_port
                )
            ],
            type="NodePort"
        )
    )

    # Create or update Service
    try:
        core_v1.create_namespaced_service(
            namespace="default",
            body=service_spec
        )
        service_action = "created"

    except ApiException as e:
        if e.status == 409:
            core_v1.replace_namespaced_service(
                name=deployment.application_name,
                namespace="default",
                body=service_spec
            )
            service_action = "updated"
        else:
            raise kubernetes_error(e)

    # An open tunnel would still point at the previous version
    stop_port_forward(deployment.application_name)

    # Record deployment history
    history_entry = {
        "application_name": deployment.application_name,
        "environment": deployment.environment,
        "cpu": deployment.cpu,
        "memory": deployment.memory,
        "replicas": deployment.replicas,
        "deployment": deployment_action,
        "service": service_action,
        "image": deployment.image,
        "container_port": deployment.container_port,
        "timestamp": datetime.utcnow().isoformat() + "Z"
    }

    deployment_history.append(history_entry)

    return {
        "message": "Deployment completed successfully",
        "application_name": deployment.application_name,
        "environment": deployment.environment,
        "deployment": deployment_action,
        "service": service_action,
        "replicas": deployment.replicas,
        "image": deployment.image,
        "container_port": deployment.container_port
    }


@app.get("/deployments/{application_name}")
def get_deployment_status(application_name: str):

    config.load_kube_config(context="kind-deployflow")
    apps_v1 = client.AppsV1Api()

    try:
        deployment = apps_v1.read_namespaced_deployment(
            name=application_name,
            namespace="default"
        )

    except ApiException as e:
        if e.status == 404:
            raise HTTPException(
                status_code=404,
                detail=f"Deployment '{application_name}' not found"
            )

        raise HTTPException(
            status_code=502,
            detail="Could not retrieve deployment from Kubernetes"
        )

    desired = deployment.spec.replicas or 0
    ready = deployment.status.ready_replicas or 0
    available = deployment.status.available_replicas or 0
    updated = deployment.status.updated_replicas or 0
    total = deployment.status.replicas or 0

    # During an update, pods from the previous version can still be ready.
    # The rollout is finished only when every pod runs the new version.
    rolled_out = (
        (deployment.status.observed_generation or 0)
        >= deployment.metadata.generation
        and updated == total == desired
    )

    message = None

    if rolled_out and ready == desired and desired > 0:
        status = "Running"
    elif message := find_failure(deployment):
        status = "Failed"
    elif ready > 0:
        status = "Partially Running"
    else:
        status = "Pending"

    return {
        "application_name": application_name,
        "status": status,
        "message": message,
        "image": deployment.spec.template.spec.containers[0].image,
        "replicas": desired,
        "ready_replicas": ready,
        "available_replicas": available
    }


@app.get("/deployments")
def get_deployment_history():

    return {
        "count": len(deployment_history),
        "deployments": deployment_history
    }


@app.get("/deployments/{application_name}/logs")
def get_deployment_logs(application_name: str):

    config.load_kube_config(context="kind-deployflow")

    core_v1 = client.CoreV1Api()

    try:
        pods = core_v1.list_namespaced_pod(
            namespace="default",
            label_selector=f"app={application_name}"
        )

    except ApiException:
        raise HTTPException(
            status_code=502,
            detail="Could not retrieve pods from Kubernetes"
        )

    if not pods.items:
        raise HTTPException(
            status_code=404,
            detail=f"No pods found for deployment '{application_name}'"
        )

    pod_logs = []

    for pod in pods.items:

        pod_name = pod.metadata.name

        try:
            logs = core_v1.read_namespaced_pod_log(
                name=pod_name,
                namespace="default",
                tail_lines=100
            )

            # Ensure logs are returned as clean text
            if isinstance(logs, bytes):
                logs = logs.decode("utf-8", errors="replace")

            elif isinstance(logs, str) and logs.startswith(("b'", 'b"')):
                try:
                    import ast
                    decoded_logs = ast.literal_eval(logs)
                    if isinstance(decoded_logs, bytes):
                        logs = decoded_logs.decode("utf-8", errors="replace")
                except (ValueError, SyntaxError, UnicodeDecodeError):
                    pass

            pod_logs.append({
                "pod": pod_name,
                "logs": logs
            })

        except ApiException:
            pod_logs.append({
                "pod": pod_name,
                "logs": "",
                "error": "Could not retrieve logs for this pod"
            })

    return {
        "application_name": application_name,
        "pod_count": len(pod_logs),
        "pods": pod_logs
    }


@app.get("/deployments/{application_name}/access")
def get_deployment_access(application_name: str):

    config.load_kube_config(context="kind-deployflow")

    core_v1 = client.CoreV1Api()

    try:
        service = core_v1.read_namespaced_service(
            name=application_name,
            namespace="default"
        )

    except ApiException as e:
        if e.status == 404:
            raise HTTPException(
                status_code=404,
                detail=f"Service '{application_name}' not found"
            )

        raise HTTPException(
            status_code=502,
            detail="Could not retrieve service from Kubernetes"
        )

    # Check for an existing port-forward
    existing = port_forward_processes.get(application_name)

    if existing:
        process = existing.get("process")
        local_port = existing.get("port")

        if process and process.poll() is None:
            return {
                "application_name": application_name,
                "service": service.metadata.name,
                "service_type": service.spec.type,
                "port": local_port,
                "url": f"http://localhost:{local_port}"
            }

        # Remove stale port-forward information
        port_forward_processes.pop(application_name, None)

    # Find an available local port
    local_port = None

    for candidate in range(8090, 8191):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", candidate))
                local_port = candidate
                break
            except OSError:
                continue

    if local_port is None:
        raise HTTPException(
            status_code=500,
            detail="No available local port found"
        )

    # Start kubectl port-forward
    process = subprocess.Popen(
        [
            "kubectl",
            "--context",
            "kind-deployflow",
            "port-forward",
            f"service/{application_name}",
            f"{local_port}:80"
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    port_forward_processes[application_name] = {
        "process": process,
        "port": local_port
    }

    # Give kubectl time to establish the tunnel
    import time
    time.sleep(1)

    if process.poll() is not None:
        port_forward_processes.pop(application_name, None)

        raise HTTPException(
            status_code=500,
            detail="Could not start Kubernetes port-forward"
        )

    return {
        "application_name": application_name,
        "service": service.metadata.name,
        "service_type": service.spec.type,
        "port": local_port,
        "url": f"http://localhost:{local_port}"
    }
