#!/bin/bash

# Exit on error
set -e

echo "🏀 NBA Aaronlytics Deployment Script"
echo "======================================"

# Check for gcloud
if ! command -v gcloud &> /dev/null; then
    echo "❌ gcloud CLI is not installed."
    echo "Please run: brew install --cask google-cloud-sdk"
    echo "Then run: gcloud init"
    exit 1
fi

# Get current project ID
PROJECT_ID=$(gcloud config get-value project)

if [ -z "$PROJECT_ID" ]; then
    echo "❌ No Google Cloud project selected."
    echo "Please run: gcloud config set project YOUR_PROJECT_ID"
    exit 1
fi

echo "✅ Using Project ID: $PROJECT_ID"

# Enable required APIs
echo "🔄 Enabling required Google Cloud APIs..."
gcloud services enable artifactregistry.googleapis.com \
    cloudbuild.googleapis.com \
    run.googleapis.com \
    firestore.googleapis.com

# Define variables
APP_NAME="nba-viz"
REGION="us-central1"
IMAGE_TAG="gcr.io/$PROJECT_ID/$APP_NAME"

# Build and Push Image
echo "🏗️  Building and submitting Docker image to Google Cloud Build..."
# We use --timeout just in case, though usually not needed for this size
gcloud builds submit --tag "$IMAGE_TAG" .

# Deploy to Cloud Run
# AI_STORAGE=firestore keeps the AI model choice and query log in Firestore (database "(default)")
# so they survive redeploys. LLM API keys are not set here: attach them once from Secret Manager
# (gcloud run services update nba-viz --update-secrets GOOGLE_API_KEY=GOOGLE_API_KEY:latest);
# later deploys keep them.
# 8Gi: the processed box scores (~1.4M rows) plus per-request work overflowed 4Gi.
# Cloud Run needs at least 2 vCPU for more than 4Gi of memory.
echo "🚀 Deploying to Cloud Run..."
gcloud run deploy "$APP_NAME" \
    --image "$IMAGE_TAG" \
    --platform managed \
    --region "$REGION" \
    --allow-unauthenticated \
    --memory 8Gi \
    --cpu 2 \
    --port 8000 \
    --update-env-vars AI_STORAGE=firestore

echo "✅ Deployment Complete!"
echo "You can manage your custom domain (nba.aaroncolesmith.com) here:"
echo "https://console.cloud.google.com/run/domains?project=$PROJECT_ID"
