    let fileExplorerRoot = null;
    let fileExplorerNodes = new Map();
    let fileExplorerOpen = new Set([""]);
    let systemFileExplorerInitialized = false;
    let systemFileExplorerRootsData = [];
    let systemFileExplorerRootId = "";
    let systemFileExplorerRelativePath = "";
    let systemFileExplorerSelectedEntry = null;