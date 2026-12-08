"use strict";

(() => {
  window.installGraphBounds=function(cy){
    if(cy.scratch("boundedViewport"))return cy.scratch("boundedViewport");
    let adjusting=false;
    function limits(){
      const nodes=cy.nodes().filter(n=>n.visible());if(!nodes.length||!cy.width()||!cy.height())return null;
      const box=nodes.boundingBox({includeLabels:true,includeOverlays:false}),zoom=cy.zoom(),padding=24;
      const enclosure=cy.scratch('readingEnclosureBounds'),painted=typeof enclosure==='function'?enclosure():enclosure;
      if(painted){box.x1=Math.min(box.x1,painted.x1);box.x2=Math.max(box.x2,painted.x2);box.y1=Math.min(box.y1,painted.y1);box.y2=Math.max(box.y2,painted.y2);}
      function axis(low,high,extent){
        if((high-low)*zoom<=extent-2*padding){const center=extent/2-(low+high)*zoom/2,travel=Math.min(80,extent*.12);return {min:center-travel,max:center+travel};}
        return {min:extent-padding-high*zoom,max:padding-low*zoom};
      }
      return {x:axis(box.x1,box.x2,cy.width()),y:axis(box.y1,box.y2,cy.height())};
    }
    function clamp(){
      if(adjusting||cy.destroyed())return;const range=limits();if(!range)return;
      const pan=cy.pan(),next={x:Math.max(range.x.min,Math.min(range.x.max,pan.x)),y:Math.max(range.y.min,Math.min(range.y.max,pan.y))};
      if(Math.abs(next.x-pan.x)<.05&&Math.abs(next.y-pan.y)<.05)return;
      adjusting=true;try{cy.pan(next);}finally{adjusting=false;}
    }
    const controller={clamp,limits};cy.scratch("boundedViewport",controller);
    cy.userZoomingEnabled(false);
    const wheel=event=>{
      if(event.target.closest?.(".anchor-corridor"))return;
      event.preventDefault();event.stopImmediatePropagation();
      // Trackpad pinch is delivered as a Ctrl-modified wheel event.
      if(event.ctrlKey){
        const rect=cy.container().getBoundingClientRect(),unit=event.deltaMode===1?16:event.deltaMode===2?cy.height():1;
        const exponent=Math.max(-.7,Math.min(.7,-event.deltaY*unit*.008));
        cy.zoom({level:Math.max(cy.minZoom(),Math.min(cy.maxZoom(),cy.zoom()*Math.exp(exponent))),renderedPosition:{x:event.clientX-rect.left,y:event.clientY-rect.top}});
        return;
      }
      cy.panBy({x:-(event.deltaX+(event.shiftKey?event.deltaY:0)),y:event.shiftKey?0:-event.deltaY});
    };
    cy.container().addEventListener("wheel",wheel,{capture:true,passive:false});
    cy.on("destroy",()=>cy.container()?.removeEventListener("wheel",wheel,true));
    cy.on("pan zoom resize",clamp);clamp();return controller;
  };
})();
