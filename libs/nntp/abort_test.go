package nntp

import (
	"bufio"
	"fmt"
	"net"
	"strings"
	"testing"
	"time"
)

func TestAbortUnblocksOverviewWithoutProtocolRead(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()

	reading := make(chan struct{})
	serverDone := make(chan struct{})
	go func() {
		defer close(serverDone)
		server, err := listener.Accept()
		if err != nil {
			return
		}
		defer server.Close()
		if _, err = fmt.Fprint(server, "200 ready\r\n"); err != nil {
			return
		}
		line, err := bufio.NewReader(server).ReadString('\n')
		if err != nil || !strings.HasPrefix(line, "OVER ") {
			return
		}
		if _, err = fmt.Fprint(server, "224 follows\r\n"); err != nil {
			return
		}
		close(reading)
		// Keep the overview body pending until Abort closes the transport.
		_, _ = bufio.NewReader(server).ReadString('\n')
	}()

	conn, err := Dial("tcp", listener.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	result := make(chan error, 1)
	go func() {
		_, err := conn.Overview(1, 2)
		result <- err
	}()
	<-reading
	if err := conn.Abort(); err != nil {
		t.Fatal(err)
	}
	select {
	case err := <-result:
		if err == nil {
			t.Fatal("Overview unexpectedly succeeded after Abort")
		}
	case <-time.After(time.Second):
		t.Fatal("Abort did not unblock Overview")
	}
	select {
	case <-serverDone:
	case <-time.After(time.Second):
		t.Fatal("server was not released after Abort")
	}
}
