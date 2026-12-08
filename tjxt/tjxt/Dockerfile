FROM registry.cn-beijing.aliyuncs.com/itcast/openjdk:17-jdk-eclipse-temurin
LABEL maintainer="研究院研发组 <research-maint@itcast.cn>"
ENV JAVA_OPTS=""
ENV TZ=Asia/Shanghai
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && groupadd -r appgroup && useradd -r -g appgroup appuser

WORKDIR /app
COPY app.jar /app/app.jar
RUN chown -R appuser:appgroup /app

USER appuser
ENTRYPOINT ["sh", "-c", "exec java $JAVA_OPTS -jar /app/app.jar"]
