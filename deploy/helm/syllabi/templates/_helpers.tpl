{{/* Resource names: "<release>-<part>", e.g. syllabi-api. */}}
{{- define "syllabi.name" -}}
{{- printf "%s-%s" .root.Release.Name .part | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{/* Labels: the standard app.kubernetes.io set. cluster.py finds API pods by component. */}}
{{- define "syllabi.selector" -}}
app.kubernetes.io/name: syllabi
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .part }}
{{- end -}}

{{- define "syllabi.labels" -}}
{{ include "syllabi.selector" . }}
app.kubernetes.io/version: {{ .root.Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .root.Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .root.Chart.Name .root.Chart.Version }}
{{- end -}}

{{/* The Syllabi image, the same one AWS Lambda runs. */}}
{{- define "syllabi.image" -}}
image: "{{ .Values.image.repository }}:{{ .Values.image.tag }}"
imagePullPolicy: {{ .Values.image.pullPolicy }}
{{- end -}}

{{/*
Locked down: not root, no privilege escalation, no Linux capabilities, read-only image
filesystem (only /tmp is writable, an in-memory emptyDir), and no Kubernetes API token,
since nothing in Syllabi talks to the Kubernetes API.
*/}}
{{- define "syllabi.podSecurity" -}}
automountServiceAccountToken: false
securityContext:
  runAsNonRoot: true
  runAsUser: 10001
  runAsGroup: 10001
  seccompProfile:
    type: RuntimeDefault
{{- end -}}

{{- define "syllabi.containerSecurity" -}}
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: ["ALL"]
{{- end -}}

{{/*
The app's settings: non-secret ones from the ConfigMap, secret ones from the Secret. The
Lambda base image keeps packages in /var/task, so run from there.
*/}}
{{- define "syllabi.appEnv" -}}
workingDir: /var/task
envFrom:
  - configMapRef:
      name: {{ include "syllabi.name" (dict "root" . "part" "config") }}
  - secretRef:
      name: {{ include "syllabi.name" (dict "root" . "part" "secrets") }}
volumeMounts:
  - name: tmp
    mountPath: /tmp
{{- end -}}

{{- define "syllabi.tmpVolume" -}}
volumes:
  - name: tmp
    emptyDir:
      medium: Memory
      sizeLimit: 64Mi
{{- end -}}
