"use strict";

// Native MCEL Worker migration candidate. The source declares the complete
// authority of this slice; marketplace wallet / payment authorities are NOT
// silently borrowed from the legacy DOM application.
const mcel = require("@mcel/app");

module.exports = mcel.defineApp(
  {id:"worker",title:"Worker",semanticVersion:"1"},
  dsl => {
    const text=dsl.field.text();
    const network=dsl.field.text().oneOf(["none","mainnet","testnet","test","dev","slh"]);
    const requestedRing=dsl.field.text().oneOf(["0","3"]);
    const availabilityMode=dsl.field.text().oneOf(["totally_idle","ai_idle"]);
    const destinationShape=dsl.field.record({
      selectedNetwork:text,connectionStatus:text,hub:text,chainId:text,
      requestedRing,assignedRing:text,entitledRing:text,availableRings:text,
      ringEntitlementState:text,workerId:text,explanation:text,
      slhEnrollment:text
    });
    const runtimeShape=dsl.field.record({
      state:text,phase:text,reason:text,activeJobs:dsl.field.integer(),
      allowedToAccept:dsl.field.boolean()
    });
    const policyShape=dsl.field.record({
      sellerEnabled:dsl.field.boolean(),availabilityMode,
      remoteEnabled:dsl.field.boolean(),remoteMode:dsl.field.text().oneOf(["never","ask-when-busy","auto-when-busy"])
    });
    const networkOption=dsl.field.record({network:text,label:text});
    const networkOptions=dsl.field.list(networkOption,{key:"network"});
    const destinations=dsl.state.derived("destinations",networkOptions);
    // Same observed LMS-SLH identities used by the SLH application. Device
    // selection is local view state, never a claim of authentication or access.
    const identityRow=dsl.field.record({deviceId:text,label:text,defaultStatus:text,accessStatus:text});
    const identityRows=dsl.field.list(identityRow,{key:"deviceId"});
    const identitySummaryShape=dsl.field.record({state:text,defaultDeviceId:text,explanation:text});
    const identities=dsl.state.derived("local-identities",identityRows);
    const identitySummary=dsl.state.derived("local-identity-status",identitySummaryShape);
    const selectedIdentity=dsl.state.rendererLocal("selected-local-identity",text,{initial:""});
    const chooseIdentity=dsl.intent.selectFromCollection("choose-identity",identities,selectedIdentity);
    // Navigation is a view selector. A Hub is a mutually exclusive choice
    // within the Hub Choice workspace, never a destination in the navigation rail.
    const view=dsl.state.rendererLocal("worker-view",
      text.oneOf(["hub-choice","worker","requester"]),{initial:"hub-choice"});
    const switchView=dsl.intent.selectView("switch-view",view);
    const inView=choice=>({state:view,equals:choice});
    const selected=dsl.state.rendererLocal("selected-network",text,{initial:""});
    const inSlhHub={all:[inView("hub-choice"),{state:selected,equals:"slh"}]};
    const inWalletHub={all:[inView("hub-choice"),{any:["mainnet","testnet","test","dev"]
      .map(choice=>({state:selected,equals:choice}))}]};
    const chooseNetwork=dsl.intent.selectFromCollection("choose-network",destinations,selected);
    const destination=dsl.state.derived("destination",destinationShape);
    const savedHubChoice=dsl.state.derived("saved-hub-choice",text);
    const runtime=dsl.state.derived("runtime",runtimeShape);
    const policy=dsl.state.derived("policy",policyShape);
    const slhTargetShape=dsl.field.record({hubUrl:text,authenticationState:text});
    const slhTarget=dsl.state.derived("slh-target",slhTargetShape);

    const observer=dsl.capability.external("worker-observer",{
      risk:"external-read",
      description:"Read-only local Worker supervisor and destination snapshot; no Hub probe or worker enrollment"
    });
    observer.operation("destinations","observeWorkerDestinations",{result:networkOptions});
    observer.operation("destination","observeWorkerDestination",{result:destinationShape});
    observer.operation("runtime","observeWorkerRuntime",{result:runtimeShape});
    observer.operation("policy","observeWorkerPolicy",{result:policyShape});
    observer.operation("slh-target","observeWorkerSlhTarget",{result:slhTargetShape});
    observer.operation("identities","observeWorkerIdentities",{result:identityRows});
    observer.operation("identity-status","observeWorkerIdentityStatus",{result:identitySummaryShape});
    // Market values are read-only observation; unavailable is not assumed.
    const marketValuesShape=dsl.field.record({
      ring:text,reliabilitySource:text,reliabilityOverall:text,reliabilityWorst:text,
      discountDial:text,basePrice:text,effectivePrice:text,
      slotsHeld:dsl.field.integer(),openAdvertisementSlot:dsl.field.integer(),freeSlotCapacity:dsl.field.integer(),slotsSource:text,
      walletCategory:text,creditsEarned:text,diagnosisReason:text,diagnosisLever:text,selectionLikelihood:text,demandBucket:text,ownPriceBucket:text,profileSource:text,diagnosisSource:text
    });
    const marketValues=dsl.state.derived("market-values",marketValuesShape);
    observer.operation("market-values","observeWorkerMarketValues",{result:marketValuesShape});
    const refreshIdentities=dsl.intent.capabilityRequest("refresh-identities",observer,
      {operation:"identities",resultTo:identities});
    const refreshIdentityStatus=dsl.intent.capabilityRequest("refresh-identity-status",observer,
      {operation:"identity-status",resultTo:identitySummary});
    const refreshDestinations=dsl.intent.capabilityRequest("refresh-destinations",observer,
      {operation:"destinations",resultTo:destinations});
    const refreshDestination=dsl.intent.capabilityRequest("refresh-destination",observer,
      {operation:"destination",resultTo:destination});
    const refreshRuntime=dsl.intent.capabilityRequest("refresh-runtime",observer,
      {operation:"runtime",resultTo:runtime});
    const refreshPolicy=dsl.intent.capabilityRequest("refresh-policy",observer,
      {operation:"policy",resultTo:policy});
    const refreshMarketValues=dsl.intent.capabilityRequest("refresh-market-values",observer,
      {operation:"market-values",resultTo:marketValues});
    // Worker dial: calibration GLM advertisement the worker acts on.
    // Unavailable is named; fake calibration is labeled fake in source.
    const calibrationDialShape=dsl.field.record({
      calibrationState:text,calibrationError:text,model:text,slug:text,report:text,
      source:text,glmEquation:text,promisedTps:text,bucketShort:text,bucketLong:text,
      contextBuckets:text,prefillLong:text,decodeLong:text,freshness:text,progressStep:text,progressPercent:text,progressElapsed:text,progressSummary:text,observedContext:text,observedTps:text,observedPrefill:text,
      speedPromiseBucket:text,speedPromiseWarning:text,discountDial:text,basePrice:text,reliabilityOverall:text,priceUnder:text,
      priceUnderWarning:text,calibrateNote:text});
    const calibrationDial=dsl.state.derived("calibration-dial",calibrationDialShape);
    observer.operation("calibration-dial","observeWorkerCalibrationDial",{result:calibrationDialShape});
    const refreshCalibrationDial=dsl.intent.capabilityRequest("refresh-calibration-dial",observer,
      {operation:"calibration-dial",resultTo:calibrationDial});
    const calibrationProgressShape=dsl.field.record({phase:text.oneOf(["IDLE","RUNNING","CANCELLING","COMPLETED","CANCELED","FAILED"]),
      revision:dsl.field.integer(),canStart:dsl.field.boolean(),canCancel:dsl.field.boolean(),progressSummary:text,measurementRevision:dsl.field.integer()});
    const calibrationProgress=dsl.state.derived("calibration-progress",calibrationProgressShape);
    observer.operation("calibration-progress","observeWorkerCalibrationProgress",{result:calibrationProgressShape});
    const refreshCalibrationProgress=dsl.intent.capabilityRequest("refresh-calibration-progress",observer,
      {operation:"calibration-progress",resultTo:calibrationProgress});
    const observedBehaviorShape=dsl.field.record({
      observedContext:text,observedTps:text,observedPrefill:text});
    const observedBehavior=dsl.state.derived("calibration-observed-behavior",observedBehaviorShape);
    observer.operation("calibration-observed-behavior","observeWorkerCalibrationBehavior",{result:observedBehaviorShape});
    const refreshObservedBehavior=dsl.intent.capabilityRequest("refresh-observed-behavior",observer,
      {operation:"calibration-observed-behavior",resultTo:observedBehavior});
    const progressViewShape=dsl.field.record({
      progressStep:text,progressPercent:text,progressElapsed:text,progressSummary:text});
    const progressView=dsl.state.derived("calibration-progress-view",progressViewShape);
    observer.operation("calibration-progress-view","observeWorkerCalibrationProgressView",{result:progressViewShape});
    const refreshProgressView=dsl.intent.capabilityRequest("refresh-progress-view",observer,
      {operation:"calibration-progress-view",resultTo:progressView});
    const calibrationControl=dsl.capability.external("worker-calibration-control",{
      risk:"consequential",
      description:"Start one shared bounded calibration (warmup discarded, cache off, windows 0-16k); single-flight, never per-click model loads"});
    calibrationControl.operation("calibrate","runWorkerCalibration",{inputs:{lifecycle:calibrationProgressShape},result:dsl.field.boolean(),risk:"consequential"});
    const calibrateWorker=dsl.intent.capabilityRequest("calibrate-worker",calibrationControl,{
      operation:"calibrate",arguments:{lifecycle:calibrationProgress},confirmationRequired:true});
    calibrationControl.operation("cancel","cancelWorkerCalibration",{inputs:{lifecycle:calibrationProgressShape},result:dsl.field.boolean(),risk:"consequential"});
    const cancelCalibration=dsl.intent.capabilityRequest("cancel-calibration",calibrationControl,{
      operation:"cancel",arguments:{lifecycle:calibrationProgress},confirmationRequired:true});
    const refreshSlhTarget=dsl.intent.capabilityRequest("refresh-slh-target",observer,
      {operation:"slh-target",resultTo:slhTarget});

    const chooser=dsl.capability.external("worker-hub-choice-control",{
      risk:"consequential",
      description:"Persist only the shared MCEL Hub Choice, never connect, authenticate or enroll"
    });
    chooser.operation("save","saveWorkerHubChoice",{
      inputs:{network:text},result:text,risk:"consequential"
    });
    const controller=dsl.capability.external("worker-destination-control",{
      risk:"consequential",
      description:"Explicitly select one Worker destination or disconnect; SLH selection never enrolls a device"
    });
    controller.operation("select","selectWorkerDestination",{
      inputs:{network:text,requestedRing},result:destinationShape,risk:"consequential"
    });
    controller.operation("disconnect","disconnectWorkerDestination",{
      result:destinationShape,risk:"consequential"
    });
    // Hub Choice persists independently of the actual Worker network session.
    const commitHubChoice=dsl.intent.capabilityRequest("commit-hub-choice",chooser,{
      operation:"save",arguments:{network:selected},resultTo:savedHubChoice,
      confirmationRequired:false
    });
    const selectDestination=dsl.intent.capabilityRequest("select-destination",controller,{
      operation:"select",inputs:{requestedRing},arguments:{network:selected},resultTo:destination,
      confirmationRequired:true
    });
    const disconnect=dsl.intent.capabilityRequest("disconnect",controller,{
      // The port verifies the disconnect postcondition before returning.
      // Publish that result to the same destination state used by the UI.
      operation:"disconnect",resultTo:destination,confirmationRequired:true
    });
    const policyWriter=dsl.capability.external("worker-policy-control",{
      risk:"consequential",description:"Save four explicit Worker policy fields; no wallet or registration authority"
    });
    policyWriter.operation("save","saveWorkerPolicy",{
      inputs:{sellerEnabled:dsl.field.boolean(),availabilityMode},
      result:policyShape,risk:"consequential"
    });
    const slhWriter=dsl.capability.external("worker-slh-target-control",{
      risk:"consequential",
      description:"Explicitly configure only the Worker managed SLH endpoint; never connect, authenticate or enroll"
    });
    slhWriter.operation("save","saveWorkerSlhTarget",{
      inputs:{hubUrl:text.pattern("^https://[^\\s/?#@]+(?::[0-9]{1,5})?/?$")},result:slhTargetShape,risk:"consequential"
    });
    const saveSlhTarget=dsl.intent.capabilityRequest("save-slh-target",slhWriter,{
      operation:"save",inputs:{hubUrl:text.pattern("^https://[^\\s/?#@]+(?::[0-9]{1,5})?/?$")},resultTo:slhTarget,confirmationRequired:true
    });
    const enrollmentShape=dsl.field.record({deviceId:text,transport:text,endpoint:text,status:text,requestId:text,role:text});
    const enrollment=dsl.state.derived("worker-enrollment",enrollmentShape);
    const enrollmentInputs={transport:text.oneOf(["local","slh","seh"]),endpoint:text};
    const enrollmentControl=dsl.capability.external("worker-enrollment",{
      risk:"consequential",description:"Request signed Worker enrollment and reobserve authorization; never approve"
    });
    enrollmentControl.operation("request","requestWorkerEnrollment",{
      inputs:{deviceId:text,...enrollmentInputs},result:enrollmentShape,risk:"consequential"
    });
    enrollmentControl.operation("status","observeWorkerEnrollment",{
      inputs:{deviceId:text,...enrollmentInputs},result:enrollmentShape,risk:"consequential"
    });
    const requestEnrollment=dsl.intent.capabilityRequest("request-enrollment",enrollmentControl,{
      operation:"request",inputs:enrollmentInputs,arguments:{deviceId:selectedIdentity},resultTo:enrollment,confirmationRequired:true
    });
    const observeEnrollment=dsl.intent.capabilityRequest("observe-enrollment",enrollmentControl,{
      operation:"status",inputs:enrollmentInputs,arguments:{deviceId:selectedIdentity},resultTo:enrollment,confirmationRequired:false
    });
    const savePolicy=dsl.intent.capabilityRequest("save-policy",policyWriter,{
      operation:"save",inputs:{sellerEnabled:dsl.field.boolean(),availabilityMode},
      resultTo:policy,confirmationRequired:true
    });

    // Legacy marketplace parity is an explicit, typed MCEL authority. The
    // existing P-256/MetaMask/MSK registration implementation remains the signer.
    const decimalText=dsl.field.decimal().precision(18).positive();
    const sellerShape=dsl.field.record({
      sellerTargetTokens:dsl.field.integer().minimum(1).maximum(128000),sellerCreditsPerToken:decimalText,
      maxConcurrency:dsl.field.integer().minimum(1).maximum(128),models:text.pattern("^[a-zA-Z0-9_.,:\\-/ ]+$"),capability:text.oneOf(["chat.completions"]),executionMode:text.oneOf(["worker_pull_v0"])
    });
    const requesterShape=dsl.field.record({
      remoteEnabled:dsl.field.boolean(),remoteMode:dsl.field.text().oneOf(["never","ask-when-busy","auto-when-busy"]),
      remoteCreditsPerToken:decimalText,remoteMaxOutputTokens:dsl.field.integer().minimum(1).maximum(128000),
      remoteDailyLimit:dsl.field.integer().minimum(0).maximum(1000000000),remoteAskBeforeSpend:dsl.field.boolean(),
      remoteOnlyWhenBusy:dsl.field.boolean()
    });
    const marketplaceStatusShape=dsl.field.record({
      network:text,connectionStatus:text,registrationStatus:text,workerId:text,
      assignedRing:text,phase:text,activeJobs:dsl.field.integer(),lastHeartbeat:text,
      lastError:text,workNowState:text,workNowExpiresAt:text,remainingSeconds:dsl.field.integer()
    });
    const marketplaceResultShape=dsl.field.record({status:text,detail:text});
    const seller=dsl.state.derived("seller-configuration",sellerShape);
    const requester=dsl.state.derived("requester-configuration",requesterShape);
    const marketplaceStatus=dsl.state.derived("marketplace-status",marketplaceStatusShape);
    const marketplaceResult=dsl.state.derived("marketplace-operation",marketplaceResultShape);
    const marketReader=dsl.capability.external("worker-marketplace-observer",{
      risk:"external-read",description:"Observe sanitized marketplace settings and supervisor status; never read credentials"
    });
    marketReader.operation("seller","observeMarketplaceSeller",{result:sellerShape});
    marketReader.operation("requester","observeMarketplaceRequester",{result:requesterShape});
    marketReader.operation("status","observeMarketplaceStatus",{result:marketplaceStatusShape});
    const refreshSeller=dsl.intent.capabilityRequest("refresh-seller",marketReader,{operation:"seller",resultTo:seller});
    const refreshRequester=dsl.intent.capabilityRequest("refresh-requester",marketReader,{operation:"requester",resultTo:requester});
    const refreshMarketplaceStatus=dsl.intent.capabilityRequest("refresh-marketplace-status",marketReader,{operation:"status",resultTo:marketplaceStatus});
    const marketWriter=dsl.capability.external("worker-marketplace-settings",{
      risk:"consequential",description:"Save bounded seller price and requester budget fields through existing Worker settings authority"
    });
    marketWriter.operation("seller","saveMarketplaceSeller",{
      inputs:{sellerTargetTokens:dsl.field.integer().minimum(1).maximum(128000),sellerCreditsPerToken:decimalText,
        maxConcurrency:dsl.field.integer().minimum(1).maximum(128),models:text.pattern("^[a-zA-Z0-9_.,:\\-/ ]+$"),capability:text.oneOf(["chat.completions"]),executionMode:text.oneOf(["worker_pull_v0"])},
      result:sellerShape,risk:"consequential"
    });
    marketWriter.operation("requester","saveMarketplaceRequester",{
      inputs:{remoteEnabled:dsl.field.boolean(),remoteMode:dsl.field.text().oneOf(["never","ask-when-busy","auto-when-busy"]),
        remoteCreditsPerToken:decimalText,remoteMaxOutputTokens:dsl.field.integer().minimum(1).maximum(128000),
        remoteDailyLimit:dsl.field.integer().minimum(0).maximum(1000000000),remoteAskBeforeSpend:dsl.field.boolean(),
        remoteOnlyWhenBusy:dsl.field.boolean()},result:requesterShape,risk:"consequential"
    });
    const saveSeller=dsl.intent.capabilityRequest("save-seller",marketWriter,{
      operation:"seller",inputs:{sellerTargetTokens:dsl.field.integer().minimum(1).maximum(128000),sellerCreditsPerToken:decimalText,
        maxConcurrency:dsl.field.integer().minimum(1).maximum(128),models:text.pattern("^[a-zA-Z0-9_.,:\\-/ ]+$"),capability:text.oneOf(["chat.completions"]),executionMode:text.oneOf(["worker_pull_v0"])},
      resultTo:seller,confirmationRequired:true
    });
    marketWriter.operation("profile","saveWorkerMarketProfile",{
      inputs:{discountDial:dsl.field.number().minimum(0).maximum(2),basePrice:dsl.field.number().minimum(0),speedPromiseBucket:dsl.field.number().minimum(0)},
      result:marketValuesShape,risk:"consequential"
    });
    const saveMarketProfile=dsl.intent.capabilityRequest("save-market-profile",marketWriter,{
      operation:"profile",inputs:{discountDial:dsl.field.number().minimum(0).maximum(2),basePrice:dsl.field.number().minimum(0),speedPromiseBucket:dsl.field.number().minimum(0)},
      resultTo:marketValues,confirmationRequired:true
    });
    const saveRequester=dsl.intent.capabilityRequest("save-requester",marketWriter,{
      operation:"requester",inputs:{remoteEnabled:dsl.field.boolean(),remoteMode:dsl.field.text().oneOf(["never","ask-when-busy","auto-when-busy"]),
        remoteCreditsPerToken:decimalText,remoteMaxOutputTokens:dsl.field.integer().minimum(1).maximum(128000),
        remoteDailyLimit:dsl.field.integer().minimum(0).maximum(1000000000),remoteAskBeforeSpend:dsl.field.boolean(),
        remoteOnlyWhenBusy:dsl.field.boolean()},resultTo:requester,confirmationRequired:true
    });
    const marketActions=dsl.capability.external("worker-marketplace-actions",{
      risk:"consequential",description:"Reuse existing marketplace wallet/MSK offer and Work Now authority; never synthesize signatures"
    });
    marketActions.operation("register","registerMarketplaceOffer",{result:marketplaceResultShape,risk:"consequential"});
    marketActions.operation("work-now","startMarketplaceWorkNow",{
      inputs:{minutes:dsl.field.integer().minimum(1).maximum(10080)},result:marketplaceResultShape,risk:"consequential"
    });
    marketActions.operation("finish","finishMarketplaceWorkNow",{result:marketplaceResultShape,risk:"consequential"});
    marketActions.operation("pause","pauseMarketplaceSelling",{result:marketplaceResultShape,risk:"consequential"});
    marketActions.operation("kill-worker","killWorkerProcess",{result:marketplaceResultShape,risk:"consequential"});
    marketActions.operation("restart-worker","restartWorkerProcess",{result:marketplaceResultShape,risk:"consequential"});
    const registerOffer=dsl.intent.capabilityRequest("register-offer",marketActions,{
      operation:"register",resultTo:marketplaceResult,confirmationRequired:true
    });
    const startWorkNow=dsl.intent.capabilityRequest("work-now",marketActions,{
      operation:"work-now",inputs:{minutes:dsl.field.integer().minimum(1).maximum(10080)},resultTo:marketplaceResult,confirmationRequired:true
    });
    const finishWorkNow=dsl.intent.capabilityRequest("finish-work-now",marketActions,{
      operation:"finish",resultTo:marketplaceResult,confirmationRequired:true
    });
    const pauseSelling=dsl.intent.capabilityRequest("pause-selling",marketActions,{
      operation:"pause",resultTo:marketplaceResult,confirmationRequired:true
    });
    const killWorker=dsl.intent.capabilityRequest("kill-worker",marketActions,{
      operation:"kill-worker",resultTo:marketplaceResult,confirmationRequired:true
    });
    const restartWorker=dsl.intent.capabilityRequest("restart-worker",marketActions,{
      operation:"restart-worker",resultTo:marketplaceResult,confirmationRequired:true
    });
    controller.operation("retry","retryWorkerDestination",{result:destinationShape,risk:"consequential"});
    const retryHub=dsl.intent.capabilityRequest("retry-hub",controller,{
      operation:"retry",resultTo:destination,confirmationRequired:true
    });
    const navigation=dsl.surface.region("app-navigation",{
      role:"navigation",priority:"secondary",prefer:{side:"start"},children:[
        dsl.surface.action("navigation-hub-worker-requester",{
          intent:switchView,
          navigationSubtitle:{
            state:selected,forValue:"hub-choice",fallback:"None",
            labels:{none:"None",mainnet:"Mainnet",testnet:"Testnet",
              test:"Local Test",dev:"Local Dev",slh:"SLH/SEH"}
          }
        })
      ]
    });
    // Identity selection is its own navigation region, as in the SLH app.
    // It is not a fourth app destination and does not authenticate a device.
    const identityNavigation=dsl.surface.region("identities",{
      role:"navigation",priority:"secondary",prefer:{side:"start"},children:[
        dsl.surface.collection("worker-local-identities",{
          key:"deviceId",fields:["label"],state:identities,
          select:chooseIdentity,clearable:true,label:"Identities",
          when:{state:identitySummary,path:"state",equals:"AVAILABLE"}
        })
      ]
    });
    const hubChoices=dsl.surface.region("hub-choices",{
      role:"main-workarea",priority:"primary",children:[
        dsl.surface.collection("hub-radio-group",{
          key:"network",fields:["label","network"],state:destinations,
          select:chooseNetwork,selectionPresentation:"radio",label:"Hub Choice",clearable:false,
          when:inView("hub-choice")
        })
      ]
    });
    const hubConnection=dsl.surface.region("hub-connection",{
      role:"main-workarea",priority:"supporting",children:[
        dsl.surface.action("retry-hub",{intent:retryHub,when:inWalletHub,enabledWhen:{state:destination,path:"selectedNetwork",notEquals:"none"}}),
        dsl.surface.action("disconnect",{intent:disconnect,when:inView("hub-choice"),enabledWhen:{state:destination,path:"selectedNetwork",notEquals:"none"}}),
        dsl.surface.text("active-hub-session",{value:destination,label:"Active Worker session (not Hub Choice)",when:inView("hub-choice")})
      ]
    });
    // Ring selection is entitlement-driven: the dropdown populates from
    // the Hub ring-entitlement check once the user has an MSK. Ring 0 is
    // available only when entitled; otherwise Ring 3. New installs default
    // to the lowest entitled ring (resolved in the observation).
    const ringTask=dsl.surface.region("worker-ring-configuration",{
      role:"defaults",priority:"supporting",prefer:{side:"bottom"},children:[
        dsl.surface.form("configure-worker-ring",{
          label:"Select your ring (Ring 0 only if your multi-session key is entitled; otherwise Ring 3)",
          fields:{requestedRing},defaults:{requestedRing:"3"},
          resetControl:false,submitLabel:"Update worker ring",intent:selectDestination,enabledWhen:{state:destination,path:"selectedNetwork",notEquals:"none"},
          acceptResult:{requestedRing:{state:destination,field:"requestedRing",pick:"requestedRing",whenIntent:refreshDestination}},
          when:inView("worker")
        }),
        dsl.surface.text("worker-hub-choice",{value:selected,label:"Hub choice",when:inView("worker")})
      ]
    });
    const slhTargetTask=dsl.surface.region("slh-target-selection",{
      role:"main-workarea",priority:"primary",children:[
        dsl.surface.form("configure-slh-target",{
          label:"SLH/SEH Hub endpoint (HTTPS)",
          fields:{hubUrl:text.pattern("^https://[^\\s/?#@]+(?::[0-9]{1,5})?/?$")},
          placeholders:{hubUrl:"https://localhost:8898"},resetControl:false,
          submitLabel:"Save SLH/SEH target",intent:saveSlhTarget,
          acceptResult:{hubUrl:{state:slhTarget,field:"hubUrl",pick:"hubUrl",whenIntent:refreshSlhTarget}},
          when:inSlhHub
        }),
        dsl.surface.text("slh-selected-local-identity",{
          label:"Identity selected for SLH/SEH access (not authenticated)",
          value:selectedIdentity,when:inSlhHub
        }),
        dsl.surface.form("request-worker-enrollment",{
          label:"Request Worker enrollment (SLH or SEH)",fields:enrollmentInputs,
          defaults:{transport:"local"},
          placeholders:{endpoint:"Local: empty; SLH: https://IP:API-port; SEH: wss://host"},
          submitLabel:"Request enrollment",resetControl:false,intent:requestEnrollment,when:inView("hub-choice")
        }),
        dsl.surface.form("observe-worker-enrollment",{
          label:"Verify enrollment / authentication",fields:enrollmentInputs,
          defaults:{transport:"local"},
          placeholders:{endpoint:"Same endpoint as enrollment"},
          submitLabel:"Verify access",resetControl:false,intent:observeEnrollment,when:inView("hub-choice")
        }),
        dsl.surface.text("worker-enrollment-status",{
          label:"Last verified enrollment result (identity and target shown; not a persistent Worker connection)",value:enrollment,when:inView("hub-choice")
        }),
        dsl.surface.text("slh-target-status",{
          label:"Configured SLH target (connection and authentication not verified)",
          value:slhTarget,when:inSlhHub
        })
      ]
    });
    // Native typed wallet operations; all presentation is generated by MCEL.
    const walletReader=dsl.capability.external("worker-wallet-observer",{risk:"external-read",description:"Observe sanitized wallet operational state"});
    const walletWriter=dsl.capability.external("worker-wallet-control",{risk:"consequential",description:"Use the established wallet signer and recovery authority"});
    const recoveryRow=dsl.field.record({id:text,value:text});
    const recoveryRows=dsl.field.list(recoveryRow,{key:"id"});
    const walletStates=[],walletIntents=[];
    const guardsShape=dsl.field.record({sessionReady:dsl.field.boolean(),connected:dsl.field.boolean(),connectReady:dsl.field.boolean(),disconnectReady:dsl.field.boolean(),faucetReady:dsl.field.boolean(),recoveryConfirmReady:dsl.field.boolean(),keyRequestReady:dsl.field.boolean(),keyRevokeReady:dsl.field.boolean(),balanceCheckReady:dsl.field.boolean(),fundingReady:dsl.field.boolean()});
    const guards=dsl.state.derived("wallet-guards",guardsShape); walletStates.push(guards);
    walletReader.operation("guards","observeWalletGuards",{result:guardsShape});
    const readGuards=dsl.intent.capabilityRequest("wallet-read-guards",walletReader,{operation:"guards",resultTo:guards}); walletIntents.push(readGuards);
    const sessionReasonShape=text;
    const sessionReason=dsl.state.derived("wallet-session-reason",sessionReasonShape); walletStates.push(sessionReason);
    walletReader.operation("session-reason","observeWalletSessionReason",{result:sessionReasonShape});
    const readSessionReason=dsl.intent.capabilityRequest("wallet-read-session-reason",walletReader,{operation:"session-reason",resultTo:sessionReason}); walletIntents.push(readSessionReason);
    const faucetReasonShape=text;
    const faucetReason=dsl.state.derived("wallet-faucet-reason",faucetReasonShape); walletStates.push(faucetReason);
    walletReader.operation("faucet-reason","observeWalletFaucetReason",{result:faucetReasonShape});
    const readFaucetReason=dsl.intent.capabilityRequest("wallet-read-faucet-reason",walletReader,{operation:"faucet-reason",resultTo:faucetReason}); walletIntents.push(readFaucetReason);
    const keyReasonShape=text;
    const keyReason=dsl.state.derived("wallet-key-reason",keyReasonShape); walletStates.push(keyReason);
    walletReader.operation("key-reason","observeWalletKeyReason",{result:keyReasonShape});
    const readKeyReason=dsl.intent.capabilityRequest("wallet-read-key-reason",walletReader,{operation:"key-reason",resultTo:keyReason}); walletIntents.push(readKeyReason);
    const fundingReasonShape=text;
    const fundingReason=dsl.state.derived("wallet-funding-reason",fundingReasonShape); walletStates.push(fundingReason);
    walletReader.operation("funding-reason","observeWalletFundingReason",{result:fundingReasonShape});
    const readFundingReason=dsl.intent.capabilityRequest("wallet-read-funding-reason",walletReader,{operation:"funding-reason",resultTo:fundingReason}); walletIntents.push(readFundingReason);
    const readinessShape=dsl.field.record({walletAddress:text,chainId:text,walletPhase:text,walletStatus:text,recoveryConfirmed:dsl.field.boolean(),keyState:text});
    const readiness=dsl.state.derived("wallet-readiness",readinessShape); walletStates.push(readiness);
    walletReader.operation("readiness","observeWalletReadiness",{result:readinessShape});
    const readReadiness=dsl.intent.capabilityRequest("wallet-read-readiness",walletReader,{operation:"readiness",resultTo:readiness}); walletIntents.push(readReadiness);
    const faucetResultShape=dsl.field.record({faucetStatus:text,faucetTransaction:text,faucetFrom:text,faucetTo:text,faucetAmount:text,faucetChain:text,faucetRuntime:text});
    const faucetResult=dsl.state.derived("wallet-faucet-result",faucetResultShape); walletStates.push(faucetResult);
    walletReader.operation("faucet-result","observeWalletFaucetResult",{result:faucetResultShape});
    const readFaucetResult=dsl.intent.capabilityRequest("wallet-read-faucet-result",walletReader,{operation:"faucet-result",resultTo:faucetResult}); walletIntents.push(readFaucetResult);
    const emailsShape=recoveryRows;
    const emails=dsl.state.derived("wallet-emails",emailsShape); walletStates.push(emails);
    walletReader.operation("emails","observeWalletEmails",{result:emailsShape});
    const readEmails=dsl.intent.capabilityRequest("wallet-read-emails",walletReader,{operation:"emails",resultTo:emails}); walletIntents.push(readEmails);
    const walletsShape=recoveryRows;
    const wallets=dsl.state.derived("wallet-wallets",walletsShape); walletStates.push(wallets);
    walletReader.operation("wallets","observeWalletWallets",{result:walletsShape});
    const readWallets=dsl.intent.capabilityRequest("wallet-read-wallets",walletReader,{operation:"wallets",resultTo:wallets}); walletIntents.push(readWallets);
    const recoveryResultShape=dsl.field.record({recoveryConfirmed:dsl.field.boolean(),walletStatus:text});
    const recoveryResult=dsl.state.derived("wallet-recovery-result",recoveryResultShape); walletStates.push(recoveryResult);
    walletReader.operation("recovery-result","observeWalletRecoveryResult",{result:recoveryResultShape});
    const readRecoveryResult=dsl.intent.capabilityRequest("wallet-read-recovery-result",walletReader,{operation:"recovery-result",resultTo:recoveryResult}); walletIntents.push(readRecoveryResult);
    const keyResultShape=dsl.field.record({keyState:text,keyId:text,keyCreated:text,keyRevoked:text});
    const keyResult=dsl.state.derived("wallet-key-result",keyResultShape); walletStates.push(keyResult);
    walletReader.operation("key-result","observeWalletKeyResult",{result:keyResultShape});
    const readKeyResult=dsl.intent.capabilityRequest("wallet-read-key-result",walletReader,{operation:"key-result",resultTo:keyResult}); walletIntents.push(readKeyResult);
    const balancesShape=dsl.field.record({walletBalance:text,bridgeBalance:text,bridgeHeld:text,bridgeSpent:text,escrowAddress:text});
    const balances=dsl.state.derived("wallet-balances",balancesShape); walletStates.push(balances);
    walletReader.operation("balances","observeWalletBalances",{result:balancesShape});
    const readBalances=dsl.intent.capabilityRequest("wallet-read-balances",walletReader,{operation:"balances",resultTo:balances}); walletIntents.push(readBalances);
    const fundingResultShape=dsl.field.record({fundingStatus:text,fundingTransaction:text,fundingAmount:text});
    const fundingResult=dsl.state.derived("wallet-funding-result",fundingResultShape); walletStates.push(fundingResult);
    walletReader.operation("funding-result","observeWalletFundingResult",{result:fundingResultShape});
    const readFundingResult=dsl.intent.capabilityRequest("wallet-read-funding-result",walletReader,{operation:"funding-result",resultTo:fundingResult}); walletIntents.push(readFundingResult);
    const selectedEmail=dsl.state.rendererLocal("wallet-selected-email",text,{initial:""});
    const selectedRecoveryWallet=dsl.state.rendererLocal("wallet-selected-recovery-wallet",text,{initial:""});
    walletStates.push(selectedEmail,selectedRecoveryWallet);
    const chooseEmail=dsl.intent.selectFromCollection("wallet-choose-email",emails,selectedEmail);
    const chooseRecoveryWallet=dsl.intent.selectFromCollection("wallet-choose-recovery-wallet",wallets,selectedRecoveryWallet);
    walletIntents.push(chooseEmail,chooseRecoveryWallet);
    walletWriter.operation("refresh","executeWalletRefresh",{result:guardsShape,risk:"consequential"});
    const cmdRefresh=dsl.intent.capabilityRequest("wallet-refresh",walletWriter,{operation:"refresh",resultTo:guards,confirmationRequired:false}); walletIntents.push(cmdRefresh);
    walletWriter.operation("connect","executeWalletConnect",{result:guardsShape,risk:"consequential"});
    const cmdConnect=dsl.intent.capabilityRequest("wallet-connect",walletWriter,{operation:"connect",resultTo:guards,confirmationRequired:false}); walletIntents.push(cmdConnect);
    walletWriter.operation("disconnect","executeWalletDisconnect",{result:guardsShape,risk:"consequential"});
    const cmdDisconnect=dsl.intent.capabilityRequest("wallet-disconnect",walletWriter,{operation:"disconnect",resultTo:guards,confirmationRequired:false}); walletIntents.push(cmdDisconnect);
    walletWriter.operation("faucet","executeWalletFaucet",{result:guardsShape,risk:"consequential"});
    const cmdFaucet=dsl.intent.capabilityRequest("wallet-faucet",walletWriter,{operation:"faucet",resultTo:guards,confirmationRequired:true}); walletIntents.push(cmdFaucet);
    walletWriter.operation("add-email","executeWalletAddEmail",{inputs:{value:text.pattern("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$")},result:guardsShape,risk:"consequential"});
    const cmdAddEmail=dsl.intent.capabilityRequest("wallet-add-email",walletWriter,{operation:"add-email",inputs:{value:text.pattern("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$")},resultTo:guards,confirmationRequired:false}); walletIntents.push(cmdAddEmail);
    walletWriter.operation("add-wallet","executeWalletAddWallet",{inputs:{value:text.pattern("^0x[0-9a-fA-F]{40}$")},result:guardsShape,risk:"consequential"});
    const cmdAddWallet=dsl.intent.capabilityRequest("wallet-add-wallet",walletWriter,{operation:"add-wallet",inputs:{value:text.pattern("^0x[0-9a-fA-F]{40}$")},resultTo:guards,confirmationRequired:false}); walletIntents.push(cmdAddWallet);
    walletWriter.operation("remove-email","executeWalletRemoveEmail",{inputs:{id:text},result:guardsShape,risk:"consequential"});
    const cmdRemoveEmail=dsl.intent.capabilityRequest("wallet-remove-email",walletWriter,{operation:"remove-email",arguments:{id:selectedEmail},resultTo:guards,confirmationRequired:true}); walletIntents.push(cmdRemoveEmail);
    walletWriter.operation("remove-wallet","executeWalletRemoveWallet",{inputs:{id:text},result:guardsShape,risk:"consequential"});
    const cmdRemoveWallet=dsl.intent.capabilityRequest("wallet-remove-wallet",walletWriter,{operation:"remove-wallet",arguments:{id:selectedRecoveryWallet},resultTo:guards,confirmationRequired:true}); walletIntents.push(cmdRemoveWallet);
    walletWriter.operation("confirm-recovery","executeWalletConfirmRecovery",{result:guardsShape,risk:"consequential"});
    const cmdConfirmRecovery=dsl.intent.capabilityRequest("wallet-confirm-recovery",walletWriter,{operation:"confirm-recovery",resultTo:guards,confirmationRequired:true}); walletIntents.push(cmdConfirmRecovery);
    walletWriter.operation("request-key","executeWalletRequestKey",{result:guardsShape,risk:"consequential"});
    const cmdRequestKey=dsl.intent.capabilityRequest("wallet-request-key",walletWriter,{operation:"request-key",resultTo:guards,confirmationRequired:false}); walletIntents.push(cmdRequestKey);
    walletWriter.operation("revoke-key","executeWalletRevokeKey",{result:guardsShape,risk:"consequential"});
    const cmdRevokeKey=dsl.intent.capabilityRequest("wallet-revoke-key",walletWriter,{operation:"revoke-key",resultTo:guards,confirmationRequired:true}); walletIntents.push(cmdRevokeKey);
    walletWriter.operation("check-balances","executeWalletCheckBalances",{result:guardsShape,risk:"consequential"});
    const cmdCheckBalances=dsl.intent.capabilityRequest("wallet-check-balances",walletWriter,{operation:"check-balances",resultTo:guards,confirmationRequired:false}); walletIntents.push(cmdCheckBalances);
    walletWriter.operation("fund","executeWalletFund",{inputs:{amountCredits:decimalText},result:guardsShape,risk:"consequential"});
    const cmdFund=dsl.intent.capabilityRequest("wallet-fund",walletWriter,{operation:"fund",inputs:{amountCredits:decimalText},resultTo:guards,confirmationRequired:true}); walletIntents.push(cmdFund);
    const gate=path=>({state:guards,path,equals:true});
    const walletText=(name,label,value)=>dsl.surface.text(name,{label,value,when:inWalletHub});
    const walletAction=(name,label,intent,path)=>dsl.surface.action(name,{label,intent,when:inWalletHub,...(path?{enabledWhen:typeof path==="string"?gate(path):path}:{})});
    const walletForm=(name,label,intent,fields,defaults,path)=>dsl.surface.form(name,{label,fields,defaults,intent,submitLabel:label,resetControl:false,when:inWalletHub,...(path?{enabledWhen:gate(path)}:{})});
    const walletCard=(name,children)=>dsl.surface.region(name,{role:"operational",priority:"supporting",children});
    const walletReadiness=walletCard("wallet-readiness",[
      walletText("wallet-session-reason","Session prerequisite",sessionReason),
      walletAction("wallet-connect","Connect Wallet",cmdConnect,"connectReady"),
      walletAction("wallet-disconnect","Force Disconnect / Reset",cmdDisconnect,"disconnectReady"),
      walletAction("wallet-refresh","Refresh",cmdRefresh),
      walletText("wallet-readiness-result","Wallet readiness",readiness)
    ]);
    const walletFaucet=walletCard("faucet-credits",[
      walletText("wallet-faucet-reason","Prerequisite",faucetReason),
      walletAction("wallet-faucet-request","Request Faucet Funds",cmdFaucet,"faucetReady"),
      walletText("wallet-faucet-result","Faucet result",faucetResult)
    ]);
    const walletRecovery=walletCard("recovery-methods",[
      walletForm("wallet-add-email","Add recovery email",cmdAddEmail,{value:text.pattern("^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$")},{} ),
      walletForm("wallet-add-wallet","Add recovery wallet",cmdAddWallet,{value:text.pattern("^0x[0-9a-fA-F]{40}$")},{} ),
      dsl.surface.collection("wallet-recovery-emails",{label:"Recovery emails",state:emails,key:"id",fields:["value"],select:chooseEmail,clearable:true,when:inWalletHub}),
      walletAction("wallet-remove-email","Remove selected email",cmdRemoveEmail,{state:selectedEmail,notEquals:""}),
      dsl.surface.collection("wallet-recovery-wallets",{label:"Recovery wallets",state:wallets,key:"id",fields:["value"],select:chooseRecoveryWallet,clearable:true,when:inWalletHub}),
      walletAction("wallet-remove-wallet","Remove selected wallet",cmdRemoveWallet,{state:selectedRecoveryWallet,notEquals:""}),
      walletAction("wallet-confirm-recovery","Confirm Local Recovery Setup",cmdConfirmRecovery,"recoveryConfirmReady"),
      walletText("wallet-recovery-result","Recovery status",recoveryResult)
    ]);
    const walletKeys=walletCard("multi-session-key",[
      walletText("wallet-key-reason","Signing prerequisite",keyReason),
      walletAction("wallet-request-key","Request New Key",cmdRequestKey,"keyRequestReady"),
      walletAction("wallet-revoke-key","Revoke Active Key",cmdRevokeKey,"keyRevokeReady"),
      walletText("wallet-key-result","Key lifecycle",keyResult)
    ]);
    const walletBridge=walletCard("bridge-account",[
      walletText("wallet-funding-reason","Funding prerequisite",fundingReason),
      walletAction("wallet-check-balances","Check Balances",cmdCheckBalances,"balanceCheckReady"),
      walletText("wallet-balances","Balance review",balances),
      walletForm("wallet-fund","Fund my bridge account",cmdFund,{amountCredits:decimalText},{amountCredits:"1"},
        "fundingReady"),
      walletText("wallet-funding-result","Funding result",fundingResult)
    ]);

    const policyTask=dsl.surface.region("worker-policy",{
      role:"defaults",priority:"supporting",prefer:{side:"bottom"},children:[
        dsl.surface.form("policy-settings",{
          fields:{sellerEnabled:dsl.field.boolean(),availabilityMode},
          defaults:{sellerEnabled:false,availabilityMode:"totally_idle"},
          resetControl:false,submitLabel:"Apply policy",intent:savePolicy,
          acceptResult:{
            sellerEnabled:{state:policy,field:"sellerEnabled",pick:"sellerEnabled",whenIntent:refreshPolicy},
            availabilityMode:{state:policy,field:"availabilityMode",pick:"availabilityMode",whenIntent:refreshPolicy}
          },when:inView("worker")
        }),
        dsl.surface.text("observed-policy",{value:policy,label:"Observed Worker policy",when:inView("worker")})
      ]
    });
    const sellerTask=dsl.surface.region("seller-offer",{
      role:"defaults",priority:"supporting",prefer:{side:"bottom"},children:[
        dsl.surface.form("seller-offer-settings",{
          label:"Seller Offer Configuration",fields:{
            sellerTargetTokens:dsl.field.integer().minimum(1).maximum(128000),sellerCreditsPerToken:decimalText,
            maxConcurrency:dsl.field.integer().minimum(1).maximum(128),models:text.pattern("^[a-zA-Z0-9_.,:\\-/ ]+$"),capability:text.oneOf(["chat.completions"]),executionMode:text.oneOf(["worker_pull_v0"])
          },defaults:{sellerTargetTokens:1024,sellerCreditsPerToken:"0.001",maxConcurrency:1,
            models:"gemma4:26b-a4b-it-q4_K_M",capability:"chat.completions",executionMode:"worker_pull_v0"},
          resetControl:false,submitLabel:"Save Seller Offer",intent:saveSeller,
          acceptResult:{
            sellerTargetTokens:{state:seller,field:"sellerTargetTokens",pick:"sellerTargetTokens",whenIntent:refreshSeller},
            sellerCreditsPerToken:{state:seller,field:"sellerCreditsPerToken",pick:"sellerCreditsPerToken",whenIntent:refreshSeller},
            maxConcurrency:{state:seller,field:"maxConcurrency",pick:"maxConcurrency",whenIntent:refreshSeller},
            models:{state:seller,field:"models",pick:"models",whenIntent:refreshSeller},
            capability:{state:seller,field:"capability",pick:"capability",whenIntent:refreshSeller},
            executionMode:{state:seller,field:"executionMode",pick:"executionMode",whenIntent:refreshSeller}
          },when:inView("worker")
        }),
        dsl.surface.text("seller-observed",{value:seller,label:"Saved seller offer",when:inView("worker")})
      ]
    });
    const workNowTask=dsl.surface.region("worker-execution",{
      role:"main-workarea",priority:"primary",children:[
        dsl.surface.form("worker-work-now",{
          label:"Work Now",fields:{minutes:dsl.field.integer().minimum(1).maximum(10080)},defaults:{minutes:60},
          resetControl:false,submitLabel:"Start Work Now",intent:startWorkNow,when:inView("worker")
        }),
        dsl.surface.text("marketplace-action-result",{value:marketplaceResult,label:"Last marketplace action",when:inView("worker")})
      ]
    });
    const marketPreferencesTask=dsl.surface.region("worker-market-preferences-region",{
      role:"main-workarea",priority:"primary",children:[
        dsl.surface.text("defaults-hub-context",{value:selected,label:"Defaults for selected hub",when:inView("worker")}),
        dsl.surface.form("worker-market-preferences",{
          label:"Worker dials: calibrate first, then frob",
          fields:{speedPromiseBucket:dsl.field.number().minimum(0),discountDial:dsl.field.number().minimum(0).maximum(2),basePrice:dsl.field.number().minimum(0)},
          defaults:{discountDial:0.75,basePrice:10},
          resetControl:false,submitLabel:"Save Market Preferences",intent:saveMarketProfile,
          acceptResult:{
            speedPromiseBucket:{state:calibrationDial,field:"speedPromiseBucket",pick:"speedPromiseBucket",whenIntent:refreshCalibrationDial},
            discountDial:{state:marketValues,field:"discountDial",pick:"discountDial",whenIntent:refreshMarketValues},
            basePrice:{state:marketValues,field:"basePrice",pick:"basePrice",whenIntent:refreshMarketValues}
          },when:inView("worker")
        }),
        dsl.surface.text("worker-dial-values",{value:calibrationDial,label:"Worker dial and calibration GLM",when:inView("worker")})
      ]
    });
    const calibrationTask=dsl.surface.region("worker-calibration-region",{
      role:"operational",priority:"primary",children:[
        dsl.surface.action("calibrate-worker",{label:"Calibrate",intent:calibrateWorker,
          when:{all:[inView("worker"),{state:calibrationProgress,path:"canCancel",equals:false}]},
          enabledWhen:{state:calibrationProgress,path:"canStart",equals:true},
          labelByState:{state:calibrationProgress,path:"phase",labels:{CANCELLING:"Canceling…"},fallback:"Calibrate"}}),
        dsl.surface.action("cancel-calibration",{label:"Cancel",intent:cancelCalibration,
          when:{all:[inView("worker"),{state:calibrationProgress,path:"canCancel",equals:true}]},
          enabledWhen:{state:calibrationProgress,path:"canCancel",equals:true}}),
        dsl.surface.text("calibration-progress",{value:progressView,label:"Calibration progress",when:inView("worker")}),
        dsl.surface.text("calibration-observed-behavior",{value:observedBehavior,label:"Observed behavior",when:inView("worker")})
      ]
    });
    const marketplaceCommands=dsl.surface.region("marketplace-commands",{
      role:"commands",priority:"primary",children:[
        dsl.surface.action("register-offer",{label:"Register / Update Offer",intent:registerOffer,when:inView("worker"),enabledWhen:{all:[{state:destination,path:"selectedNetwork",notEquals:"none"},{state:destination,path:"connectionStatus",equals:"connected"}]}}),
        dsl.surface.action("finish-after-current-request",{label:"Finish after current request",intent:finishWorkNow,when:inView("worker")}),
        dsl.surface.action("pause-selling",{intent:pauseSelling,when:inView("worker"),enabledWhen:{all:[{state:destination,path:"selectedNetwork",notEquals:"none"},{state:destination,path:"connectionStatus",equals:"connected"}]}}),
        dsl.surface.action("kill-worker",{label:"Kill worker process",intent:killWorker,when:inView("worker")}),
        dsl.surface.action("restart-worker",{label:"Restart worker process",intent:restartWorker,when:inView("worker")})
      ]
    });
    const requesterTask=dsl.surface.region("requester-limits",{
      role:"defaults",priority:"supporting",prefer:{side:"bottom"},children:[
        dsl.surface.form("requester-spending-policy",{
          label:"Requester Spending and Consent",fields:{
            remoteEnabled:dsl.field.boolean(),remoteMode:dsl.field.text().oneOf(["never","ask-when-busy","auto-when-busy"]),
            remoteCreditsPerToken:decimalText,remoteMaxOutputTokens:dsl.field.integer().minimum(1).maximum(128000),
            remoteDailyLimit:dsl.field.integer().minimum(0).maximum(1000000000),remoteAskBeforeSpend:dsl.field.boolean(),
            remoteOnlyWhenBusy:dsl.field.boolean()
          },defaults:{remoteEnabled:false,remoteMode:"ask-when-busy",remoteCreditsPerToken:"0.001",
            remoteMaxOutputTokens:1024,remoteDailyLimit:100000,remoteAskBeforeSpend:true,remoteOnlyWhenBusy:true},
          resetControl:false,submitLabel:"Save Requester Limits",intent:saveRequester,
          acceptResult:{
            remoteEnabled:{state:requester,field:"remoteEnabled",pick:"remoteEnabled",whenIntent:refreshRequester},
            remoteMode:{state:requester,field:"remoteMode",pick:"remoteMode",whenIntent:refreshRequester},
            remoteCreditsPerToken:{state:requester,field:"remoteCreditsPerToken",pick:"remoteCreditsPerToken",whenIntent:refreshRequester},
            remoteMaxOutputTokens:{state:requester,field:"remoteMaxOutputTokens",pick:"remoteMaxOutputTokens",whenIntent:refreshRequester},
            remoteDailyLimit:{state:requester,field:"remoteDailyLimit",pick:"remoteDailyLimit",whenIntent:refreshRequester},
            remoteAskBeforeSpend:{state:requester,field:"remoteAskBeforeSpend",pick:"remoteAskBeforeSpend",whenIntent:refreshRequester},
            remoteOnlyWhenBusy:{state:requester,field:"remoteOnlyWhenBusy",pick:"remoteOnlyWhenBusy",whenIntent:refreshRequester}
          },when:inView("requester")
        }),
        dsl.surface.text("requester-observed",{value:requester,label:"Saved requester limits",when:inView("requester")})
      ]
    });
    const requesterContext=dsl.surface.region("requester-context",{
      role:"main-workarea",priority:"primary",children:[
        dsl.surface.text("requester-hub",{
          value:destination,label:"Requester Hub context (remote spend enforcement remains server-owned)",
          when:inView("requester")
        }),
        dsl.surface.text("requester-selected-identity",{
          value:selectedIdentity,label:"Local identity (not authenticated)",when:inView("requester")
        })
      ]
    });
    const observations=dsl.surface.region("runtime-observation",{
      role:"inspector",priority:"supporting",prefer:{side:"end"},children:[
        dsl.surface.text("runtime-status",{value:runtime,label:"Worker supervisor",when:inView("worker")}),
        dsl.surface.text("marketplace-runtime",{value:marketplaceStatus,label:"Registration, work-now and supervisor evidence",when:inView("worker")}),
        dsl.surface.text("worker-market-values",{value:marketValues,label:"Ring 3 market values and diagnosis",when:inView("worker")}),
        dsl.surface.text("last-operation",{
          value:destination,label:"Verified Hub operation result",when:inView("hub-choice")
        })
      ]
    });
    const activity=dsl.surface.region("activity",{
      role:"status",priority:"supporting",children:[
        dsl.surface.receipt("worker-activity",{entries:[
          dsl.activity.info("Hub choice changed",{intent:commitHubChoice,dispositions:["completed"]}),
          dsl.activity.warn("Hub choice refused",{intent:commitHubChoice,dispositions:["refused","failed","unknown"]}),
          dsl.activity.info("Worker ring updated",{intent:selectDestination,dispositions:["completed"]}),
          dsl.activity.warn("Destination change refused",{intent:selectDestination,dispositions:["refused","failed","unknown"]}),
          dsl.activity.info("Worker disconnected",{intent:disconnect,dispositions:["completed"]}),
          dsl.activity.info("SLH target configured (not authenticated)",{intent:saveSlhTarget,dispositions:["completed"]}),
          dsl.activity.warn("SLH target configuration refused",{intent:saveSlhTarget,dispositions:["refused","failed","unknown"]}),
          dsl.activity.info("Policy saved",{intent:savePolicy,dispositions:["completed"]}),
          dsl.activity.warn("Policy save refused",{intent:savePolicy,dispositions:["refused","failed","unknown"]}),
          dsl.activity.info("Seller offer saved",{intent:saveSeller,dispositions:["completed"]}),
          dsl.activity.info("Market preferences saved",{intent:saveMarketProfile,dispositions:["completed"]}),
          dsl.activity.warn("Market preferences refused",{intent:saveMarketProfile,dispositions:["refused","failed","unknown"]}),
          dsl.activity.info("Calibration start accepted",{intent:calibrateWorker,dispositions:["completed"]}),
          dsl.activity.info("Calibration cancellation requested",{intent:cancelCalibration,dispositions:["completed"]}),
          dsl.activity.warn("Calibration cancellation refused",{intent:cancelCalibration,dispositions:["refused","failed","unknown"]}),
          dsl.activity.warn("Calibration refused",{intent:calibrateWorker,dispositions:["refused","failed","unknown"]}),
          dsl.activity.warn("Seller offer save refused",{intent:saveSeller,dispositions:["refused","failed","unknown"]}),
          dsl.activity.info("Offer registration requested",{intent:registerOffer,dispositions:["completed"]}),
          dsl.activity.warn("Offer registration refused",{intent:registerOffer,dispositions:["refused","failed","unknown"]}),
          dsl.activity.info("Work Now started",{intent:startWorkNow,dispositions:["completed"]}),
          dsl.activity.info("Finish after current request",{intent:finishWorkNow,dispositions:["completed"]}),
          dsl.activity.info("Selling paused",{intent:pauseSelling,dispositions:["completed"]}),
          dsl.activity.info("Requester limits saved",{intent:saveRequester,dispositions:["completed"]}),
          dsl.activity.warn("Requester limits refused",{intent:saveRequester,dispositions:["refused","failed","unknown"]})
        ]})
      ]
    });
    const surface=dsl.surface.define("worker",{
      purpose:"manage",
      root:dsl.surface.region("source",{children:[navigation,identityNavigation,hubChoices,hubConnection,walletReadiness,walletFaucet,walletRecovery,walletKeys,walletBridge,slhTargetTask,workNowTask,marketplaceCommands,requesterContext,observations,policyTask,sellerTask,calibrationTask,marketPreferencesTask,ringTask,requesterTask,activity]}),
      relations:[dsl.surface.relate(navigation,"selects",hubChoices),
        dsl.surface.relate(identityNavigation,"selects",hubChoices),
        dsl.surface.relate(observations,"informs",hubChoices),
        dsl.surface.relate(observations,"informs",ringTask),
        dsl.surface.relate(walletReadiness,"informs",walletFaucet),
        dsl.surface.relate(walletReadiness,"informs",walletKeys),
        dsl.surface.relate(walletReadiness,"informs",walletBridge),
        dsl.surface.relate(observations,"informs",policyTask),
        dsl.surface.relate(sellerTask,"informs",workNowTask),
        dsl.surface.relate(activity,"reports-for",hubChoices)]
    });
    return {
      states:[...walletStates,view,destinations,selected,identities,identitySummary,selectedIdentity,destination,savedHubChoice,runtime,policy,slhTarget,seller,requester,marketplaceStatus,marketplaceResult,enrollment,marketValues,calibrationDial,calibrationProgress,observedBehavior,progressView],
      capabilities:[walletReader,walletWriter,observer,chooser,controller,policyWriter,slhWriter,marketReader,marketWriter,marketActions,enrollmentControl,calibrationControl],
      intents:[...walletIntents,switchView,chooseNetwork,chooseIdentity,refreshIdentities,refreshIdentityStatus,
        refreshDestinations,refreshDestination,refreshRuntime,refreshPolicy,
        refreshSlhTarget,refreshMarketValues,refreshCalibrationDial,refreshCalibrationProgress,refreshObservedBehavior,refreshProgressView,calibrateWorker,cancelCalibration,commitHubChoice,selectDestination,disconnect,savePolicy,saveSlhTarget,refreshSeller,refreshRequester,refreshMarketplaceStatus,saveSeller,saveRequester,saveMarketProfile,registerOffer,startWorkNow,finishWorkNow,pauseSelling,killWorker,restartWorker,retryHub,requestEnrollment,observeEnrollment],
      surfaces:[surface]
    };
  }
);
