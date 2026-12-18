# Lab | Build one Spring Boot artifact and select the synthetic service at startup
FROM maven:3.9.11-amazoncorretto-21 AS build
WORKDIR /build
COPY pom.xml .
COPY src src
RUN mvn -B -ntp package

FROM amazoncorretto:21-al2023-headless
WORKDIR /app
COPY --from=build /build/target/shop.jar .
USER 10001:10001
ENTRYPOINT ["java", "-jar", "shop.jar"]
