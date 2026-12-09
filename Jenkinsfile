pipeline {
    agent any

    triggers {
        pollSCM('H/2 * * * *')
    }

    environment {
        IMAGE_NAME = "iot-mqtt-dashboard"
        CONTAINER_NAME = "iot-dashboard"
        APP_PORT = "5002"
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Validate Syntax') {
            steps {
                sh '''
                    docker run --rm -v "$WORKSPACE:/app" -w /app python:3.12-slim \
                    python -m py_compile app.py sensor_store.py test_dashboard.py agent.py
                '''
            }
        }

        stage('Test') {
            steps {
                sh '''
                    docker run --rm -e AUTO_START_MQTT=false -v "$WORKSPACE:/app" -w /app python:3.12-slim \
                    sh -c "pip install --no-cache-dir -r requirements.txt && pytest -v"
                '''
            }
        }

        stage('Build') {
            steps {
                sh 'docker build -t ${IMAGE_NAME}:${BUILD_NUMBER} .'
            }
        }

        stage('Deploy') {
            steps {
                sh '''
                    docker rm -f ${CONTAINER_NAME} || true
                    docker run -d --name ${CONTAINER_NAME} -p ${APP_PORT}:5000 ${IMAGE_NAME}:${BUILD_NUMBER}
                '''
            }
        }

        stage('Verify') {
            steps {
                sh '''
                    sleep 3
                    curl -f http://127.0.0.1:${APP_PORT}/api/sensors
                '''
            }
        }
    }

    post {
        success {
            echo 'IoT Monitoring Dashboard deployed successfully on port 5002.'
        }
    }
}