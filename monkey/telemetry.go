package main
import("encoding/json";"fmt";"sync/atomic";"time";"github.com/Tensai75/nntp")
var telemetryPhase atomic.Value
func startTelemetry() func(){
 done:=make(chan struct{});telemetryPhase.Store("connecting")
 go func(){ticker:=time.NewTicker(2*time.Second);defer ticker.Stop();for {select{case <-done:return;case <-ticker.C:
 b,a,e,r:=nntp.Progress();payload,_:=json.Marshal(map[string]interface{}{"phase":telemetryPhase.Load(),"blocks":b,"articles":a,"errors":e,"requests":r});fmt.Printf("\nMONKEY_PROGRESS %s\n",payload)
 }}}();return func(){close(done)}
}
