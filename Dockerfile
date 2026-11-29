FROM nodered/node-red:5.0.8@sha256:b5adb6c9dd29ab80c852d82bc87daed84e729dcff9b00ca1bf958e6de470f2c1
WORKDIR /usr/src/node-red
COPY --chown=node-red:node-red iot/flujo_temperatura.json devops/receptor.cjs devops/settings.cjs /opt/receptor/
USER node-red
RUN node /opt/receptor/receptor.cjs /opt/receptor/flujo_temperatura.json /opt/receptor/flows.json
EXPOSE 1880
ENTRYPOINT ["node","node_modules/node-red/red.js"]
CMD ["--userDir","/tmp/receptor","--settings","/opt/receptor/settings.cjs","/opt/receptor/flows.json"]
