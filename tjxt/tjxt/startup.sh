#!/bin/sh
cd /usr/local/src/script || exit 1
BASE_PATH='/usr/local/src/tianji/tjxt'
PROJECT_NAME=""
PROJECT_PATH=''
CONTAINER_NAME=""
JAVA_OPTS="-Xms512m -Xmx512m"
PORT=8080
DEBUG_PORT=0
while getopts "c:n:d:p:o:a:" opt; do
    case $opt in
         c) CONTAINER_NAME=$OPTARG ;;
         n) PROJECT_NAME=$OPTARG ;;
         d) PROJECT_PATH=$OPTARG ;;
         p) PORT=$OPTARG ;;
         o) [ -n "$OPTARG" ] && JAVA_OPTS=$OPTARG ;;
         a) [ -n "$OPTARG" ] && DEBUG_PORT=$OPTARG ;;
         ?) echo "unknown argument"; exit 1 ;;
    esac
done
if [ "$DEBUG_PORT" != "0" ]; then
  JAVA_OPTS="${JAVA_OPTS} -agentlib:jdwp=transport=dt_socket,server=y,suspend=n,address=127.0.0.1:5005"
fi
IMAGE_NAME="${CONTAINER_NAME}:latest"
echo "copy jar from ${BASE_PATH}/${PROJECT_PATH}"
rm -f app.jar
cp "${BASE_PATH}/${PROJECT_PATH}/target/${PROJECT_NAME}.jar" ./app.jar || exit 1

echo "begin to build ${PROJECT_NAME} image"
docker build -t "${IMAGE_NAME}" . || exit 1
echo "${PROJECT_NAME} image build success, java_opts = $JAVA_OPTS"

[ -n "$(docker ps -aq --filter "name=^/${CONTAINER_NAME}$")" ] && docker rm -f "${CONTAINER_NAME}"

echo "begin to create container ${CONTAINER_NAME}, port: ${PORT}"
if [ "$DEBUG_PORT" = "0" ]; then
  docker run -d --name "${CONTAINER_NAME}" \
   -p "${PORT}:${PORT}" \
   --restart=always \
   -e JAVA_OPTS="${JAVA_OPTS}" \
   -e SPRING_PROFILES_ACTIVE=test \
   "${IMAGE_NAME}" || exit 1
else
  docker run -d --name "${CONTAINER_NAME}" \
   -p "${PORT}:${PORT}" \
   --restart=always \
   -p "127.0.0.1:${DEBUG_PORT}:5005" \
   -e JAVA_OPTS="${JAVA_OPTS}" \
   -e SPRING_PROFILES_ACTIVE=test \
   "${IMAGE_NAME}" || exit 1
fi
echo "container is running now"
exit 0
